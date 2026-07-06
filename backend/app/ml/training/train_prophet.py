"""
Facebook Prophet layer — proposal section 5.3:

"Facebook Prophet runs in parallel per kecamatan, extracting trend,
weekly/yearly seasonality, and a holiday-effect coefficient. This
coefficient is stacked as an additional XGBoost input feature."

This module trains one Prophet model per kecamatan (44 total) on that
district's historical daily series, feeding it the same event calendar used
elsewhere (via Prophet's native `holidays` dataframe mechanism — exactly
matching the proposal's stated reason for choosing Prophet: "native holiday
and special-event handling"). For each date in the training set, we extract
Prophet's decomposed holiday-effect component (`holidays` column from
`predict()`) as a single scalar and hand it back to be merged into the
XGBoost feature frame as `prophet_holiday_effect`.

Runtime note: fitting 44 independent Prophet models is the correct
per-kecamatan approach the proposal specifies, but is the slowest step in
the pipeline (~2-8s per model depending on series length). The training
script runs this once per ForecastRun, not per-request.
"""
from __future__ import annotations

import logging
import warnings
from datetime import date

import pandas as pd

from app.ml.data.seed_data import EVENT_TYPE_CONFIG, KNOWN_NATIONAL_EVENTS_2026

logger = logging.getLogger("wastewise.training.prophet")

# Prophet is chatty (cmdstanpy INFO logs); suppress at import time.
logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
logging.getLogger("prophet").setLevel(logging.WARNING)


def _build_holidays_df(min_date: date, max_date: date) -> pd.DataFrame:
    """
    Prophet's expected holidays schema: columns ['holiday', 'ds'] (+ optional
    lower_window/upper_window). We reuse KNOWN_NATIONAL_EVENTS_2026 plus a
    lightweight recurrence across the training window's years, mirroring the
    same approximate-recurrence logic used in synthetic_generator.py so
    Prophet and the synthetic data share one consistent notion of "when do
    events happen historically."
    """
    rows = []
    for ev in KNOWN_NATIONAL_EVENTS_2026:
        base_date = date.fromisoformat(ev["date"])
        cfg = EVENT_TYPE_CONFIG.get(ev["type"], {})
        # window widens for higher-impact events, giving Prophet a few days
        # on either side to attribute spillover effects (e.g. pre-Idul Fitri
        # exodus waste patterns), matching how event_mult is computed
        # elsewhere with a +/-2 day window.
        window = 2 if cfg.get("risk") in ("high", "critical") else 1
        for year_offset in range(0, (max_date.year - min_date.year) + 1):
            try:
                shifted = base_date.replace(year=base_date.year + year_offset)
            except ValueError:
                continue
            if min_date <= shifted <= max_date:
                rows.append(
                    {
                        "holiday": ev["type"],
                        "ds": pd.Timestamp(shifted),
                        "lower_window": -window,
                        "upper_window": window,
                    }
                )
    if not rows:
        return pd.DataFrame(columns=["holiday", "ds", "lower_window", "upper_window"])
    return pd.DataFrame(rows)


def train_prophet_for_kecamatan(
    kecamatan_id: str, series_df: pd.DataFrame
) -> tuple[object, pd.DataFrame]:
    """
    Fit one Prophet model for a single kecamatan's daily series.

    Parameters
    ----------
    series_df : columns ['record_date', 'volume_tonnes'], one row per day,
        sorted ascending, for this kecamatan only.

    Returns
    -------
    (fitted_model, effects_df) where effects_df has columns
    ['record_date', 'prophet_holiday_effect', 'prophet_trend',
    'prophet_yhat'] for every date in series_df.
    """
    from prophet import Prophet  # local import: heavy dependency, only load when training runs

    df = series_df.rename(columns={"record_date": "ds", "volume_tonnes": "y"}).copy()
    df["ds"] = pd.to_datetime(df["ds"])

    min_date, max_date = df["ds"].min().date(), df["ds"].max().date()
    holidays_df = _build_holidays_df(min_date, max_date)

    model = Prophet(
        holidays=holidays_df if not holidays_df.empty else None,
        yearly_seasonality=True,
        weekly_seasonality=True,
        daily_seasonality=False,
        seasonality_mode="multiplicative",  # event/seasonal spikes scale with baseline, not additive
        interval_width=0.95,  # matches proposal's "95% confidence intervals"
    )

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model.fit(df[["ds", "y"]])

    forecast = model.predict(df[["ds"]])

    effects = pd.DataFrame(
        {
            "record_date": forecast["ds"].dt.date,
            "prophet_holiday_effect": forecast["holidays"] if "holidays" in forecast.columns else 0.0,
            "prophet_trend": forecast["trend"],
            "prophet_yhat": forecast["yhat"],
        }
    )
    effects["kecamatan_id"] = kecamatan_id
    return model, effects


def train_prophet_all_kecamatan(
    waste_df: pd.DataFrame, kecamatan_ids: list[str]
) -> pd.DataFrame:
    """
    Runs train_prophet_for_kecamatan for every kecamatan and concatenates
    the effects. Models themselves are not persisted (only the extracted
    scalar effects are needed downstream) to keep ml_artifacts/ small —
    Prophet models are cheap to refit at each monthly retrain.
    """
    all_effects = []
    for i, kec_id in enumerate(kecamatan_ids):
        series = (
            waste_df[waste_df["kecamatan_id"] == kec_id][["record_date", "volume_tonnes"]]
            .sort_values("record_date")
            .reset_index(drop=True)
        )
        if len(series) < 30:
            logger.warning("Skipping Prophet for %s — only %d rows", kec_id, len(series))
            continue
        try:
            _, effects = train_prophet_for_kecamatan(kec_id, series)
            all_effects.append(effects)
        except Exception as exc:  # noqa: BLE001
            logger.error("Prophet training failed for %s: %s", kec_id, exc)
            continue
        if (i + 1) % 10 == 0:
            logger.info("Prophet: trained %d/%d kecamatan", i + 1, len(kecamatan_ids))

    if not all_effects:
        raise RuntimeError("Prophet training produced zero successful fits — aborting ensemble.")

    return pd.concat(all_effects, ignore_index=True)
