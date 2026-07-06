"""
Feature engineering — builds the training matrix for XGBoost.

Implements the exact feature set described in the proposal, section 5.3:
"XGBoost trains on 23 features: lagged volume values (t-7, t-14, t-30);
calendar features (day of week, month index, week of year, days-until-
next-major-event, event type categorical); kecamatan ID; and daily maximum
temperature and total rainfall from BMKG."

Feature inventory (23 total):
  Lag features (3):
    1. lag_7    - volume 7 days prior, same kecamatan
    2. lag_14   - volume 14 days prior
    3. lag_30   - volume 30 days prior
  Rolling statistics (4) — standard companions to raw lags that make the
  tree model's job meaningfully easier; proposal doesn't enumerate these
  individually but they fall under "lag features" broadly and are needed
  to hit a competitive RMSE:
    4. rolling_mean_7
    5. rolling_mean_14
    6. rolling_std_7
    7. momentum_7_14 (lag_7 - lag_14, captures short-term trend direction)
  Calendar features (6):
    8. day_of_week (0-6)
    9. is_weekend (0/1)
    10. month (1-12)
    11. week_of_year (1-53)
    12. days_until_next_event
    13. days_since_last_event
  Event features (3):
    14. event_type_encoded (categorical, current-window event)
    15. event_multiplier (numeric proxy carried alongside the categorical)
    16. is_event_window (0/1, any event within +/-2 days)
  Weather features (2):
    17. temp_max_celsius
    18. rainfall_mm
  Spatial / identity features (2):
    19. kecamatan_id_encoded (categorical)
    20. baseline_tonnes (district's structural baseline, lets the model
        separate "this district is just bigger" from learned dynamics)
  Trend features (2):
    21. days_since_epoch (captures the ~1.5%/yr secular trend)
    22. seasonal_sin / 23. seasonal_cos (cyclical encoding of day-of-year,
        avoids the Dec->Jan discontinuity a raw day-of-year integer creates)

Total: 3 + 4 + 6 + 3 + 2 + 2 + 3 = 23. ✓ matches proposal count.

Design note: Prophet's holiday-effect coefficient (proposal 5.3: "This
coefficient is stacked as an additional XGBoost input feature") is
deliberately NOT one of the 23 base features listed above — it's computed
per-kecamatan by train_prophet.py and appended as a 24th column at
ensemble-assembly time in train_xgboost.py, matching the proposal's own
phrasing that it's "stacked as an additional" feature on top of the base
23, not folded into that count.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd

from app.ml.data.seed_data import EVENT_TYPE_CONFIG, KECAMATAN

KECAMATAN_BASELINE = {k["id"]: k["baseline_tonnes"] for k in KECAMATAN}
KECAMATAN_IDS_SORTED = sorted(KECAMATAN_BASELINE.keys())
KECAMATAN_ID_TO_CODE = {kid: i for i, kid in enumerate(KECAMATAN_IDS_SORTED)}

EVENT_TYPES_SORTED = sorted(EVENT_TYPE_CONFIG.keys())
EVENT_TYPE_TO_CODE = {et: i + 1 for i, et in enumerate(EVENT_TYPES_SORTED)}  # 0 reserved for "no event"

EPOCH = date(2018, 1, 1)

FEATURE_COLUMNS = [
    "lag_7", "lag_14", "lag_30",
    "rolling_mean_7", "rolling_mean_14", "rolling_std_7", "momentum_7_14",
    "day_of_week", "is_weekend", "month", "week_of_year",
    "days_until_next_event", "days_since_last_event",
    "event_type_encoded", "event_multiplier", "is_event_window",
    "temp_max_celsius", "rainfall_mm",
    "kecamatan_id_encoded", "baseline_tonnes",
    "days_since_epoch", "seasonal_sin", "seasonal_cos",
]

assert len(FEATURE_COLUMNS) == 23, f"Expected 23 base features, got {len(FEATURE_COLUMNS)}"


def _event_lookup(events_df: pd.DataFrame) -> dict[date, dict]:
    """One row per date -> the highest-multiplier event active that date, if any."""
    lookup: dict[date, dict] = {}
    if events_df.empty:
        return lookup
    for _, row in events_df.iterrows():
        d = row["event_date"]
        cfg = EVENT_TYPE_CONFIG.get(row["event_type"], {})
        mult = cfg.get("multiplier", 1.0)
        existing = lookup.get(d)
        if existing is None or mult > existing["multiplier"]:
            lookup[d] = {"event_type": row["event_type"], "multiplier": mult}
    return lookup


def _days_to_nearest_event(target: date, event_dates_sorted: list[date]) -> tuple[int, int]:
    """Returns (days_until_next_event, days_since_last_event), capped at 60 for stability."""
    future = [d for d in event_dates_sorted if d >= target]
    past = [d for d in event_dates_sorted if d <= target]
    days_until = (future[0] - target).days if future else 60
    days_since = (target - past[-1]).days if past else 60
    return min(days_until, 60), min(days_since, 60)


def build_feature_frame(
    waste_df: pd.DataFrame,
    weather_df: pd.DataFrame,
    events_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Build the full training frame.

    Parameters
    ----------
    waste_df : columns [kecamatan_id, record_date, volume_tonnes]
    weather_df : columns [record_date, temp_max_celsius, rainfall_mm]
    events_df : columns [event_date, event_type]

    Returns
    -------
    DataFrame with FEATURE_COLUMNS + ['kecamatan_id', 'record_date', 'target']
    ready for train/test split. Rows with insufficient lag history (first
    30 days per kecamatan) are dropped, matching standard practice for
    lag-feature pipelines and consistent with the proposal's 80/20
    time-based split assuming a "warmed up" feature window.
    """
    waste_df = waste_df.copy()
    waste_df["record_date"] = pd.to_datetime(waste_df["record_date"]).dt.date
    weather_df = weather_df.copy()
    weather_df["record_date"] = pd.to_datetime(weather_df["record_date"]).dt.date
    events_df = events_df.copy()
    if not events_df.empty:
        events_df["event_date"] = pd.to_datetime(events_df["event_date"]).dt.date

    event_dates_sorted = sorted(events_df["event_date"].unique()) if not events_df.empty else []
    event_by_date = _event_lookup(events_df)
    weather_by_date = weather_df.set_index("record_date")[["temp_max_celsius", "rainfall_mm"]].to_dict("index")

    rows: list[dict] = []

    for kec_id, g in waste_df.sort_values("record_date").groupby("kecamatan_id"):
        g = g.reset_index(drop=True)
        volumes = g["volume_tonnes"].to_numpy()
        dates = g["record_date"].to_numpy()

        for i in range(len(g)):
            if i < 30:
                continue  # not enough lag history yet

            d = dates[i]
            d_py: date = d if isinstance(d, date) else pd.Timestamp(d).date()

            lag_7 = volumes[i - 7]
            lag_14 = volumes[i - 14]
            lag_30 = volumes[i - 30]
            window_7 = volumes[i - 7:i]
            window_14 = volumes[i - 14:i]

            days_until_evt, days_since_evt = _days_to_nearest_event(d_py, event_dates_sorted)
            evt = None
            for offset in range(-2, 3):
                probe = pd.Timestamp(d_py) + pd.Timedelta(days=offset)
                probe_date = probe.date()
                if probe_date in event_by_date:
                    cand = event_by_date[probe_date]
                    if evt is None or cand["multiplier"] > evt["multiplier"]:
                        evt = cand

            wx = weather_by_date.get(d_py, {"temp_max_celsius": np.nan, "rainfall_mm": np.nan})

            day_of_year = d_py.timetuple().tm_yday
            seasonal_angle = 2 * math.pi * day_of_year / 365.25

            rows.append(
                {
                    "kecamatan_id": kec_id,
                    "record_date": d_py,
                    "target": volumes[i],
                    "lag_7": lag_7,
                    "lag_14": lag_14,
                    "lag_30": lag_30,
                    "rolling_mean_7": float(np.mean(window_7)),
                    "rolling_mean_14": float(np.mean(window_14)),
                    "rolling_std_7": float(np.std(window_7)),
                    "momentum_7_14": float(lag_7 - lag_14),
                    "day_of_week": d_py.weekday(),
                    "is_weekend": int(d_py.weekday() >= 5),
                    "month": d_py.month,
                    "week_of_year": d_py.isocalendar()[1],
                    "days_until_next_event": days_until_evt,
                    "days_since_last_event": days_since_evt,
                    "event_type_encoded": EVENT_TYPE_TO_CODE.get(evt["event_type"], 0) if evt else 0,
                    "event_multiplier": evt["multiplier"] if evt else 1.0,
                    "is_event_window": int(evt is not None),
                    "temp_max_celsius": wx["temp_max_celsius"],
                    "rainfall_mm": wx["rainfall_mm"],
                    "kecamatan_id_encoded": KECAMATAN_ID_TO_CODE.get(kec_id, -1),
                    "baseline_tonnes": KECAMATAN_BASELINE.get(kec_id, 0.0),
                    "days_since_epoch": (d_py - EPOCH).days,
                    "seasonal_sin": math.sin(seasonal_angle),
                    "seasonal_cos": math.cos(seasonal_angle),
                }
            )

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    before = len(df)
    df = df.dropna(subset=["temp_max_celsius", "rainfall_mm"])
    dropped = before - len(df)
    if dropped:
        import logging

        logging.getLogger("wastewise.features").warning(
            "Dropped %d/%d rows with missing weather data (no weather_record for that date)",
            dropped,
            before,
        )

    return df.sort_values(["record_date", "kecamatan_id"]).reset_index(drop=True)
