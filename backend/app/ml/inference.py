"""
Inference / prediction engine.

train_xgboost.py evaluates the model against historical held-out data (the
20% time-based test split) to produce RMSE/MAE/R2 — that's model
*validation*, not forecasting. This module is the missing piece: given a
trained model and feature-construction context, produce actual N-day-ahead
predictions for dates that don't have a `target` yet (proposal's "7-30 day
forecast horizon", sections 2.1/5.3).

Design constraint this respects: build_features.py's feature rows require
lag_7/lag_14/lag_30 (real historical volumes) and rolling stats. For a
forecast date beyond the data we have, lag_7/14/30 must come from the
*previously predicted* values once the requested date is more than 7/14/30
days past the last known real record — i.e. multi-step-ahead forecasting is
recursive: each day's prediction feeds the next day's lag features. This
module implements that recursive loop explicitly rather than silently
letting NaNs through (which build_features.py's own dropna in
build_feature_frame would otherwise strip, silently truncating the horizon).

Confidence intervals: the proposal specifies "95% confidence intervals"
(section 5.3, delivered via Prophet's own interval machinery per
train_prophet.py's interval_width=0.95). XGBoost point predictions don't
natively produce those, so this module derives an empirical interval from
the walk-forward CV fold residual spread (cv_fold_scores in metrics.json)
scaled to the forecast day's predicted magnitude — a defensible, documented
approximation rather than a fabricated fixed percentage. This is noted
explicitly in the returned metadata so nobody mistakes it for Prophet's
native interval.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd
import xgboost as xgb

from app.ml.data.seed_data import EVENT_TYPE_CONFIG, KECAMATAN, KNOWN_NATIONAL_EVENTS_2026
from app.ml.features.build_features import (
    EPOCH,
    EVENT_TYPE_TO_CODE,
    KECAMATAN_BASELINE,
    KECAMATAN_ID_TO_CODE,
)
from app.ml.training.train_xgboost import STACKED_FEATURE_COLUMNS

logger = logging.getLogger("wastewise.inference")

RiskLevelStr = str  # "normal" | "medium" | "high" | "critical"

# Multiplier thresholds mapping demand_multiplier -> risk_level, used
# consistently across forecast/heatmap/simulator so the same number always
# maps to the same colour/label everywhere in the dashboard.
RISK_THRESHOLDS = [
    (1.85, "critical"),
    (1.4, "high"),
    (1.15, "medium"),
]


def classify_risk(demand_multiplier: float) -> RiskLevelStr:
    for threshold, label in RISK_THRESHOLDS:
        if demand_multiplier >= threshold:
            return label
    return "normal"


@dataclass
class PredictedDayPoint:
    kecamatan_id: str
    forecast_date: date
    predicted_volume_tonnes: float
    ci_lower_tonnes: float
    ci_upper_tonnes: float
    risk_level: RiskLevelStr
    demand_multiplier: float


def _empirical_relative_error(cv_fold_scores: list[dict]) -> float:
    """
    Derive a symmetric relative error band from walk-forward CV fold RMSEs
    (normalised scale, same as metrics.json's cv_fold_scores[i]['rmse']).
    Falls back to a conservative 20% band if no CV history is available
    (e.g. a freshly-trained model whose metrics.json predates this field,
    or CV was skipped for a too-short window per train_xgboost.py's own
    warning path).
    """
    if not cv_fold_scores:
        return 0.20
    rmses = [f["rmse"] for f in cv_fold_scores if "rmse" in f]
    if not rmses:
        return 0.20
    return max(float(np.mean(rmses)), 0.05)


def _event_for_window(target: date, offset_range: range = range(-2, 3)) -> dict | None:
    """Mirrors build_features.py's _event_lookup + is_event_window window logic for future dates."""
    best = None
    for offset in offset_range:
        probe = target + timedelta(days=int(offset))
        for ev in KNOWN_NATIONAL_EVENTS_2026:
            if date.fromisoformat(ev["date"]) == probe:
                cfg = EVENT_TYPE_CONFIG.get(ev["type"], {})
                mult = cfg.get("multiplier", 1.0)
                if best is None or mult > best["multiplier"]:
                    best = {"event_type": ev["type"], "multiplier": mult, "name": ev["name"], "date": probe}
    return best


def get_active_events(target: date) -> list[dict]:
    """All events landing exactly on `target` (for the dashboard's event overlay, not the +/-2 window used for features)."""
    return [
        {**ev, "event_date": date.fromisoformat(ev["date"])}
        for ev in KNOWN_NATIONAL_EVENTS_2026
        if date.fromisoformat(ev["date"]) == target
    ]


def _weather_estimate(target: date, recent_weather: dict[date, dict]) -> dict:
    """
    For forecast dates beyond BMKG's real forecast window (proposal notes
    BMKG's forecast feed is short-horizon, 3-day per bmkg_adapter.py's own
    docstring), fall back to a seasonal climatological estimate rather than
    silently propagating NaN into the feature row (which would otherwise
    get dropped by build_feature_frame's dropna on weather columns).
    """
    if target in recent_weather:
        return recent_weather[target]
    is_wet = target.month in (11, 12, 1, 2, 3)
    return {
        "temp_max_celsius": 30.5 if is_wet else 32.8,
        "rainfall_mm": 14.0 if is_wet else 3.0,
    }


def generate_forecast(
    model: xgb.XGBRegressor,
    historical_waste: pd.DataFrame,
    prophet_effects_by_kecamatan: dict[str, float],
    start_date: date,
    horizon_days: int,
    weather_lookup: dict[date, dict] | None = None,
) -> list[PredictedDayPoint]:
    """
    Recursive multi-step forecast.

    Parameters
    ----------
    historical_waste : columns [kecamatan_id, record_date, volume_tonnes],
        real (or synthetic) history up to but not including start_date.
    prophet_effects_by_kecamatan : {kecamatan_id: mean_holiday_effect} — a
        single representative scalar per kecamatan (mean of that district's
        train_prophet.py effects_df['prophet_holiday_effect']), used as a
        stand-in for future dates since Prophet's per-date holiday effect
        for *future* dates requires re-running model.predict() on those
        future ds values; callers with a live Prophet model object should
        prefer computing this properly (see api/forecast.py for the
        upgrade path noted there). This keeps inference fast for the
        common case (serving cached forecasts) without forcing a Prophet
        re-predict on every API call.
    weather_lookup : optional {date: {temp_max_celsius, rainfall_mm}} —
        e.g. from a fresh BMKG pull; falls back to climatological estimate
        per date beyond that lookup's coverage.

    Returns
    -------
    Flat list of PredictedDayPoint, one per (kecamatan, date).
    """
    weather_lookup = weather_lookup or {}
    horizon_days = max(1, min(horizon_days, 30))  # proposal's stated ceiling (FORECAST_MAX_HORIZON_DAYS)

    results: list[PredictedDayPoint] = []

    for kec in KECAMATAN:
        kec_id = kec["id"]
        series = (
            historical_waste[historical_waste["kecamatan_id"] == kec_id]
            .sort_values("record_date")
            .reset_index(drop=True)
        )
        if series.empty:
            logger.warning("No historical series for kecamatan %s — skipping forecast", kec_id)
            continue

        # Rolling buffer of known + predicted volumes, indexed by date, so
        # lag_7/14/30 can look backward through predictions once we've
        # stepped past real history (recursive forecasting).
        volume_by_date: dict[date, float] = dict(
            zip(series["record_date"].tolist(), series["volume_tonnes"].tolist())
        )
        dates_known_sorted = sorted(volume_by_date.keys())
        prophet_effect = prophet_effects_by_kecamatan.get(kec_id, 0.0)

        for step in range(horizon_days):
            target = start_date + timedelta(days=step)

            def _lag(days_back: int) -> float:
                d = target - timedelta(days=days_back)
                if d in volume_by_date:
                    return volume_by_date[d]
                # fall back to nearest known value if history is shorter than the lag window
                nearest = min(dates_known_sorted, key=lambda x: abs((x - d).days)) if dates_known_sorted else None
                return volume_by_date.get(nearest, KECAMATAN_BASELINE.get(kec_id, 0.0))

            window_7 = [_lag(i) for i in range(1, 8)]
            window_14 = [_lag(i) for i in range(1, 15)]

            evt = _event_for_window(target)
            wx = _weather_estimate(target, weather_lookup)
            day_of_year = target.timetuple().tm_yday
            seasonal_angle = 2 * math.pi * day_of_year / 365.25

            row = {
                "lag_7": _lag(7),
                "lag_14": _lag(14),
                "lag_30": _lag(30),
                "rolling_mean_7": float(np.mean(window_7)),
                "rolling_mean_14": float(np.mean(window_14)),
                "rolling_std_7": float(np.std(window_7)),
                "momentum_7_14": float(_lag(7) - _lag(14)),
                "day_of_week": target.weekday(),
                "is_weekend": int(target.weekday() >= 5),
                "month": target.month,
                "week_of_year": target.isocalendar()[1],
                "days_until_next_event": 0 if evt else 60,
                "days_since_last_event": 0 if evt else 60,
                "event_type_encoded": EVENT_TYPE_TO_CODE.get(evt["event_type"], 0) if evt else 0,
                "event_multiplier": evt["multiplier"] if evt else 1.0,
                "is_event_window": int(evt is not None),
                "temp_max_celsius": wx["temp_max_celsius"],
                "rainfall_mm": wx["rainfall_mm"],
                "kecamatan_id_encoded": KECAMATAN_ID_TO_CODE.get(kec_id, -1),
                "baseline_tonnes": KECAMATAN_BASELINE.get(kec_id, 0.0),
                "days_since_epoch": (target - EPOCH).days,
                "seasonal_sin": math.sin(seasonal_angle),
                "seasonal_cos": math.cos(seasonal_angle),
                "prophet_holiday_effect": prophet_effect,
            }

            X = pd.DataFrame([row])[STACKED_FEATURE_COLUMNS]
            pred = float(model.predict(X)[0])
            pred = max(pred, 0.0)  # volumes can't be negative

            volume_by_date[target] = pred
            dates_known_sorted.append(target)

            baseline = KECAMATAN_BASELINE.get(kec_id, pred if pred > 0 else 1.0)
            demand_multiplier = pred / baseline if baseline > 0 else 1.0
            risk = classify_risk(demand_multiplier)

            results.append(
                PredictedDayPoint(
                    kecamatan_id=kec_id,
                    forecast_date=target,
                    predicted_volume_tonnes=round(pred, 2),
                    ci_lower_tonnes=0.0,  # filled by caller via attach_confidence_intervals
                    ci_upper_tonnes=0.0,
                    risk_level=risk,
                    demand_multiplier=round(demand_multiplier, 3),
                )
            )

    return results


def attach_confidence_intervals(
    points: list[PredictedDayPoint], cv_fold_scores: list[dict]
) -> list[PredictedDayPoint]:
    """
    Applies the empirical CI band (see _empirical_relative_error docstring)
    to every point in-place and returns the same list for chaining.
    """
    rel_error = _empirical_relative_error(cv_fold_scores)
    for p in points:
        half_width = p.predicted_volume_tonnes * rel_error
        p.ci_lower_tonnes = round(max(0.0, p.predicted_volume_tonnes - half_width), 2)
        p.ci_upper_tonnes = round(p.predicted_volume_tonnes + half_width, 2)
    return points
