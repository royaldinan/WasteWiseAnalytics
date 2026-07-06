"""
In-process model registry.

Reads ForecastRun rows (is_active=True) from Postgres to know *which*
model_version is currently being served, then loads that version's
artifacts from disk via train_xgboost.load_model(). Caches the loaded
XGBoost model + metrics dict in memory (module-level singleton) so
/forecast and /heatmap requests don't deserialize the model file on every
call — only on first request after a process start or after a retrain
flips the active model.

This intentionally does NOT cache the Prophet holiday-effect scalars
beyond what's needed for inference.generate_forecast's simplified
future-effect stand-in (see inference.py docstring for the exact
limitation and upgrade path). Prophet models themselves are never
persisted (train_prophet.py's own design choice — cheap to refit), so
there is nothing to load back for Prophet at serve time; only the mean
per-kecamatan effect extracted from the last training run is kept, read
from ForecastRun.notes / a dedicated column at train time.
"""
from __future__ import annotations

import logging
import threading

import xgboost as xgb
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import ForecastRun
from app.ml.training.train_xgboost import load_model

logger = logging.getLogger("wastewise.registry")
settings = get_settings()

_lock = threading.Lock()
_cached_model: xgb.XGBRegressor | None = None
_cached_metrics: dict | None = None
_cached_version: str | None = None
_cached_prophet_effects: dict[str, float] = {}


class NoActiveModelError(RuntimeError):
    """Raised when /forecast or /heatmap is called before any model has been trained."""


def get_active_forecast_run(db: Session) -> ForecastRun | None:
    return db.execute(
        select(ForecastRun).where(ForecastRun.is_active.is_(True)).order_by(ForecastRun.run_at.desc())
    ).scalars().first()


def get_active_model(db: Session) -> tuple[xgb.XGBRegressor, dict, dict[str, float]]:
    """
    Returns (model, metrics_dict, prophet_effects_by_kecamatan). Thread-safe
    lazy load + cache; re-loads only when the active ForecastRun's
    model_version differs from what's cached (i.e. after a retrain).
    """
    global _cached_model, _cached_metrics, _cached_version, _cached_prophet_effects

    active_run = get_active_forecast_run(db)
    if active_run is None:
        raise NoActiveModelError(
            "No active ForecastRun found — run scripts/run_training.py (or trigger "
            "POST /api/v1/retrain) before requesting forecasts."
        )

    with _lock:
        if _cached_model is not None and _cached_version == active_run.model_version:
            return _cached_model, _cached_metrics, _cached_prophet_effects

        logger.info("Loading model artifacts for version=%s (cache miss/stale)", active_run.model_version)
        model, metrics = load_model(active_run.model_version, settings.MODEL_ARTIFACT_DIR)

        # Prophet per-kecamatan mean effect is stashed inside cv_fold_scores under a
        # reserved key by scripts/run_training.py at save time (see that script) —
        # avoids adding a new DB migration for a single small dict.
        prophet_effects: dict[str, float] = {}
        if active_run.cv_fold_scores and isinstance(active_run.cv_fold_scores, dict):
            prophet_effects = active_run.cv_fold_scores.get("_prophet_effects_by_kecamatan", {})

        _cached_model = model
        _cached_metrics = metrics
        _cached_version = active_run.model_version
        _cached_prophet_effects = prophet_effects

        return _cached_model, _cached_metrics, _cached_prophet_effects


def invalidate_cache() -> None:
    """Call after a retrain writes a new active ForecastRun so the next request reloads."""
    global _cached_model, _cached_metrics, _cached_version, _cached_prophet_effects
    with _lock:
        _cached_model = None
        _cached_metrics = None
        _cached_version = None
        _cached_prophet_effects = {}
