"""
Shared training/retrain pipeline — the one place that knows how to go from
"nothing trained yet" to "a new active ForecastRun planners can query".

Three callers share this module rather than each re-implementing the same
sequence (a repeat of the manhour.py 3-tuple-vs-5-tuple mismatch bug from
the previous session is exactly what this file exists to prevent):
  - scripts/run_training.py    — manual/first-run, CLI entry point
  - app/api/routes/retrain.py  — admin-triggered on-demand retrain
  - app/ml/training/scheduler.py — monthly APScheduler job (proposal 5.5)

Pipeline steps, matching proposal section 5.3 exactly:
  1. Ensure kecamatan/municipality reference data + national event
     calendar are seeded (idempotent — safe to call every time).
  2. Run ingestion (synthetic generator or live adapters, per
     settings.USE_LIVE_DATA_SOURCES) to populate waste/weather/event rows.
  3. Pull the full historical window back out of Postgres as DataFrames.
  4. build_feature_frame() -> the 23 base features.
  5. train_prophet_all_kecamatan() -> per-kecamatan holiday-effect series,
     merged in as feature #24 (merge_prophet_effects).
  6. train_xgboost_ensemble() -> walk-forward CV + final fit + held-out eval.
  7. save_model_artifacts() -> ml_artifacts/<version>/{xgboost_model.json,
     metrics.json} on disk.
  8. Write one ForecastRun row (metadata + CV scores, with the Prophet
     per-kecamatan mean effect smuggled into cv_fold_scores under the
     reserved `_prophet_effects_by_kecamatan` key — see registry.py's
     get_active_model docstring, this is the write-side counterpart of
     that read-side logic) + deactivate any previously-active run.
  9. registry.invalidate_cache() so the next API request picks up the
     new version immediately instead of serving a stale cached model.

Deliberately does NOT write ForecastPoint rows for the training window —
ForecastPoint is populated lazily per-request by the recursive forecast
engine (inference.generate_forecast), not pre-computed at train time. The
proposal's "point forecasts... aggregated to a 7-30 day rolling window"
(5.3) describes serving-time behaviour, not a training-time batch job.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    EventCalendarEntry,
    ForecastRun,
    Kecamatan,
    Municipality,
    WasteRecord,
    WeatherRecord,
)
from app.ml import registry
from app.ml.data.ingestion import ensure_kecamatan_seeded, run_ingestion, seed_reference_calendar
from app.ml.data.seed_data import KECAMATAN, MUNICIPALITIES
from app.ml.features.build_features import KECAMATAN_IDS_SORTED, build_feature_frame
from app.ml.training.train_prophet import train_prophet_all_kecamatan
from app.ml.training.train_xgboost import (
    merge_prophet_effects,
    save_model_artifacts,
    train_xgboost_ensemble,
)

logger = logging.getLogger("wastewise.training.pipeline")
settings = get_settings()


class RetrainError(RuntimeError):
    """Raised when any pipeline step fails — callers surface str(exc) to the admin/operator."""


@dataclass
class PipelineResult:
    model_version: str
    rmse: float
    mae: float
    r2: float
    n_training_samples: int
    forecast_run_id: str


def ensure_reference_data_seeded(db: Session) -> None:
    """
    Idempotent guard for kecamatan/municipality + national event calendar.
    ensure_kecamatan_seeded() only *checks* (per its own docstring in
    ingestion.py) — this function is what actually performs the insert,
    matching the finding from the previous session that a seed script
    needs to do this itself.
    """
    if ensure_kecamatan_seeded(db):
        logger.info("Reference data already seeded — skipping kecamatan/municipality insert.")
    else:
        logger.info("Seeding %d municipalities and %d kecamatan...", len(MUNICIPALITIES), len(KECAMATAN))
        for m in MUNICIPALITIES:
            db.add(Municipality(id=m["id"], name=m["name"], color_hex=m["color_hex"]))
        db.flush()  # municipalities must exist before kecamatan FK insert
        for k in KECAMATAN:
            db.add(
                Kecamatan(
                    id=k["id"],
                    name=k["name"],
                    municipality_id=k["municipality_id"],
                    latitude=k["latitude"],
                    longitude=k["longitude"],
                    baseline_tonnes=k["baseline_tonnes"],
                    population_estimate=k.get("population_estimate"),
                )
            )
        db.commit()
        logger.info("Reference data seeded.")

    existing_events = db.execute(select(EventCalendarEntry.id).limit(1)).first()
    if existing_events is None:
        n = seed_reference_calendar(db)
        logger.info("Seeded %d national calendar events.", n)


def _load_training_frames(db: Session) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Pulls the full historical window back out of Postgres as the three DataFrames build_feature_frame expects."""
    waste_rows = db.execute(
        select(WasteRecord.kecamatan_id, WasteRecord.record_date, WasteRecord.volume_tonnes)
    ).all()
    waste_df = pd.DataFrame(waste_rows, columns=["kecamatan_id", "record_date", "volume_tonnes"])

    weather_rows = db.execute(
        select(WeatherRecord.record_date, WeatherRecord.temp_max_celsius, WeatherRecord.rainfall_mm)
    ).all()
    weather_df = pd.DataFrame(weather_rows, columns=["record_date", "temp_max_celsius", "rainfall_mm"])

    event_rows = db.execute(select(EventCalendarEntry.event_date, EventCalendarEntry.event_type)).all()
    events_df = pd.DataFrame(event_rows, columns=["event_date", "event_type"])

    return waste_df, weather_df, events_df


def train_and_activate(
    db: Session,
    start: date | None = None,
    end: date | None = None,
    run_ingestion_step: bool = True,
) -> PipelineResult:
    """
    Runs the full pipeline end to end and leaves exactly one ForecastRun
    marked is_active=True on success. Raises RetrainError (never lets a
    raw exception propagate) so callers can surface a clean message.

    run_ingestion_step=False lets scripts/run_training.py be called again
    against already-ingested data without re-running the (slower)
    ingestion step — used by its --skip-ingestion flag.
    """
    try:
        ensure_reference_data_seeded(db)

        if run_ingestion_step:
            result = run_ingestion(db, start=start, end=end)
            db.commit()
            logger.info(
                "Ingestion complete (mode=%s): %d waste rows, %d weather rows, %d event rows. Warnings: %s",
                result.mode, result.waste_rows_written, result.weather_rows_written,
                result.event_rows_written, result.warnings,
            )

        waste_df, weather_df, events_df = _load_training_frames(db)
        if waste_df.empty:
            raise RetrainError("No waste records in database after ingestion — cannot train.")

        logger.info("Building feature frame from %d waste rows...", len(waste_df))
        feature_df = build_feature_frame(waste_df, weather_df, events_df)
        if feature_df.empty:
            raise RetrainError(
                "Feature frame is empty after lag-window drop — historical window is too short "
                "(need 30+ days per kecamatan minimum)."
            )

        logger.info("Training Prophet per kecamatan (%d districts)...", len(KECAMATAN_IDS_SORTED))
        prophet_effects_df = train_prophet_all_kecamatan(waste_df, KECAMATAN_IDS_SORTED)

        feature_df = merge_prophet_effects(feature_df, prophet_effects_df)

        logger.info("Training XGBoost ensemble on %d feature rows...", len(feature_df))
        training_result = train_xgboost_ensemble(feature_df)

        model_version = f"v{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        save_model_artifacts(training_result, model_version, settings.MODEL_ARTIFACT_DIR)

        # Per-kecamatan mean Prophet effect — the compact scalar summary
        # inference.generate_forecast actually consumes at serve time (see
        # that module's docstring for why only the mean, not the full
        # series, is carried forward into serving).
        prophet_mean_by_kecamatan = (
            prophet_effects_df.groupby("kecamatan_id")["prophet_holiday_effect"].mean().round(4).to_dict()
        )

        # Deactivate any previously-active run, then insert the new one as
        # active — kept in a single transaction so /forecast never
        # observes a moment with zero or two active runs.
        db.execute(
            ForecastRun.__table__.update().where(ForecastRun.is_active.is_(True)).values(is_active=False)
        )

        forecast_run = ForecastRun(
            run_at=datetime.now(timezone.utc),
            horizon_days=settings.FORECAST_MAX_HORIZON_DAYS,
            model_version=model_version,
            rmse=training_result.rmse,
            mae=training_result.mae,
            r2=training_result.r2,
            n_features=training_result.n_features,
            n_training_samples=training_result.n_training_samples,
            # cv_fold_scores is a dict column carrying both the real
            # walk-forward CV list AND the Prophet effects under a
            # reserved key — see registry.get_active_model's read-side
            # docstring, this is that mechanism's write side.
            cv_fold_scores={
                "folds": training_result.cv_fold_scores,
                "_prophet_effects_by_kecamatan": prophet_mean_by_kecamatan,
            },
            feature_importance=training_result.feature_importance,
            is_active=True,
            training_data_source="synthetic" if not settings.USE_LIVE_DATA_SOURCES else "live",
            notes=(
                f"rmse_raw_tonnes={training_result.rmse_raw_tonnes}, "
                f"mae_raw_tonnes={training_result.mae_raw_tonnes}, "
                f"n_test_samples={training_result.n_test_samples}"
            ),
        )
        db.add(forecast_run)
        db.commit()
        db.refresh(forecast_run)

        registry.invalidate_cache()

        logger.info(
            "Training complete. New active model_version=%s RMSE(norm)=%.4f [target<=%.3f, benchmark=%.3f]",
            model_version, training_result.rmse, settings.TARGET_RMSE, settings.BENCHMARK_RMSE,
        )

        return PipelineResult(
            model_version=model_version,
            rmse=training_result.rmse,
            mae=training_result.mae,
            r2=training_result.r2,
            n_training_samples=training_result.n_training_samples,
            forecast_run_id=str(forecast_run.id),
        )

    except RetrainError:
        db.rollback()
        raise
    except Exception as exc:  # noqa: BLE001 — deliberately broad: this is the pipeline's outermost boundary
        db.rollback()
        logger.exception("Training pipeline failed")
        raise RetrainError(f"Training pipeline failed: {exc}") from exc
