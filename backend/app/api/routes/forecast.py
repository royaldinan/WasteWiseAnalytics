"""
Forecast endpoint — proposal section 2.1 output (1): "tabular volume and
risk-level forecast per district and date" and the underlying data for
output (3) "event overlay". Also the data source the /heatmap endpoint
reshapes (colour-graded map is the same forecast, grouped by date instead
of flattened).

GET /api/v1/forecast?horizon_days=7&start_date=2026-07-03
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_current_user
from app.db.models import Kecamatan, User, WasteRecord
from app.db.session import get_db
from app.ml.inference import attach_confidence_intervals, generate_forecast, get_active_events
from app.ml.registry import NoActiveModelError, get_active_forecast_run, get_active_model
from app.schemas import (
    DailyForecastOut,
    EventOut,
    ForecastPointOut,
    ForecastResponse,
    ForecastRunMeta,
)

router = APIRouter(prefix="/forecast", tags=["forecast"])
settings = get_settings()

_WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _citywide_risk(day_points: list) -> tuple[str, float]:
    """Citywide risk = risk level of the citywide-aggregate demand multiplier, not the max of any single kecamatan."""
    from app.ml.inference import classify_risk

    total_pred = sum(p.predicted_volume_tonnes for p in day_points)
    total_baseline = sum(
        settings.BASELINE_DAILY_TONNES / 44 for _ in day_points
    )  # fallback if baseline lookup unavailable
    # Prefer summing real per-kecamatan baselines when available via KECAMATAN_BASELINE
    from app.ml.features.build_features import KECAMATAN_BASELINE

    total_baseline = sum(KECAMATAN_BASELINE.get(p.kecamatan_id, 0.0) for p in day_points) or total_baseline
    multiplier = total_pred / total_baseline if total_baseline > 0 else 1.0
    return classify_risk(multiplier), round(multiplier, 3)


@router.get("", response_model=ForecastResponse)
def get_forecast(
    horizon_days: int = Query(default=7, ge=settings.FORECAST_MIN_HORIZON_DAYS, le=settings.FORECAST_MAX_HORIZON_DAYS),
    start_date: date | None = Query(default=None, description="Defaults to tomorrow"),
    kecamatan_id: str | None = Query(default=None, description="Filter to a single kecamatan"),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> ForecastResponse:
    start = start_date or (date.today() + timedelta(days=1))

    try:
        model, metrics, prophet_effects = get_active_model(db)
    except NoActiveModelError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    active_run = get_active_forecast_run(db)

    # Pull recent real history (last 60 days) as the recursive forecast's seed window.
    lookback_start = start - timedelta(days=60)
    waste_rows = db.execute(
        select(WasteRecord.kecamatan_id, WasteRecord.record_date, WasteRecord.volume_tonnes).where(
            WasteRecord.record_date >= lookback_start, WasteRecord.record_date < start
        )
    ).all()
    if not waste_rows:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No historical waste data available to seed forecast — run ingestion first.",
        )

    import pandas as pd

    waste_df = pd.DataFrame(waste_rows, columns=["kecamatan_id", "record_date", "volume_tonnes"])

    points = generate_forecast(
        model=model,
        historical_waste=waste_df,
        prophet_effects_by_kecamatan=prophet_effects,
        start_date=start,
        horizon_days=horizon_days,
    )
    points = attach_confidence_intervals(points, metrics.get("cv_fold_scores", []))

    if kecamatan_id:
        points = [p for p in points if p.kecamatan_id == kecamatan_id]
        if not points:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown kecamatan_id '{kecamatan_id}'")

    kec_lookup = {
        k.id: k for k in db.execute(select(Kecamatan)).scalars().all()
    }
    if not kec_lookup:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Kecamatan reference table is empty — run scripts/seed_db.py first.",
        )

    by_date: dict[date, list] = defaultdict(list)
    for p in points:
        by_date[p.forecast_date].append(p)

    days_out: list[DailyForecastOut] = []
    for d in sorted(by_date.keys()):
        day_points = by_date[d]
        citywide_risk, citywide_mult = _citywide_risk(day_points)
        active_events = [
            EventOut(
                id=f"{ev['type']}-{ev['event_date'].isoformat()}",
                event_date=ev["event_date"],
                event_type=ev["type"],
                name=ev["name"],
                location=ev.get("location"),
                estimated_footfall=None,
                risk_source="public_calendar",
            )
            for ev in get_active_events(d)
        ]

        kec_points = []
        for p in day_points:
            kec = kec_lookup.get(p.kecamatan_id)
            if kec is None:
                continue
            kec_points.append(
                ForecastPointOut(
                    kecamatan_id=p.kecamatan_id,
                    kecamatan_name=kec.name,
                    municipality_id=kec.municipality_id,
                    forecast_date=p.forecast_date,
                    predicted_volume_tonnes=p.predicted_volume_tonnes,
                    ci_lower_tonnes=p.ci_lower_tonnes,
                    ci_upper_tonnes=p.ci_upper_tonnes,
                    risk_level=p.risk_level,
                    demand_multiplier=p.demand_multiplier,
                )
            )

        days_out.append(
            DailyForecastOut(
                forecast_date=d,
                day_of_week=_WEEKDAY_NAMES[d.weekday()],
                is_weekend=d.weekday() >= 5,
                total_volume_tonnes=round(sum(p.predicted_volume_tonnes for p in day_points), 2),
                citywide_risk_level=citywide_risk,
                demand_multiplier=citywide_mult,
                active_events=active_events,
                kecamatan=kec_points,
            )
        )

    meta = ForecastRunMeta(
        id=str(active_run.id),
        run_at=active_run.run_at,
        horizon_days=horizon_days,
        model_version=active_run.model_version,
        rmse=active_run.rmse,
        mae=active_run.mae,
        r2=active_run.r2,
        n_features=active_run.n_features,
        n_training_samples=active_run.n_training_samples,
        training_data_source=active_run.training_data_source,
        target_rmse=settings.TARGET_RMSE,
        benchmark_rmse=settings.BENCHMARK_RMSE,
    )

    return ForecastResponse(meta=meta, days=days_out)
