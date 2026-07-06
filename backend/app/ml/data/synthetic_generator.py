"""
Synthetic historical data generator.

WHY THIS EXISTS (read this before touching the model):
The proposal's RMSE 0.138 claim (section 5.3) was validated against real
SIPSN / data.jakarta.go.id records (2018-2025) that were not reachable from
the sandbox this system was built in — no live internet access to those
specific government portals during development. See docs/DATA_INTEGRATION.md
for exactly what to verify and how, once this runs somewhere with real
network access.

To avoid shipping an app with fake numbers pretending to be real, this
generator is openly synthetic and documented as such everywhere it's used
(ForecastRun.training_data_source = 'synthetic', shown in the dashboard's
model info panel). It is NOT a demo shortcut — the statistical structure
below (seasonality, event multipliers, weather correlation, autocorrelated
noise) is deliberately realistic so that:
  1. XGBoost + Prophet train on genuinely learnable signal, not noise
  2. The full pipeline (ingestion -> features -> training -> serving) is
     exercised end-to-end exactly as it will run in production
  3. Swapping this module for the real ingestion adapter is a drop-in
     replacement — same output schema, same downstream code, zero changes
     needed to models/API/frontend.

BASELINE CALIBRATION (kecamatan `baseline_tonnes` values in seed_data.py):
One real dataset was obtained (Jakarta Barat, city-level, 2012-2015 annual
figures — see jakarta_opendata_adapter.py's module docstring for the full
provenance and caveats) and used to calibrate, not replace, the synthetic
baselines:
  1. The most recent real figure (7,200 m3/day, 2015) was converted to
     tonnes using an assumed 0.30 tonnes/m3 mixed-MSW density (a
     documented assumption, not a value from the source — revisit if a
     more specific Jakarta-waste-composition figure surfaces), giving a
     ~2,160 tonnes/day anchor for Jakarta Barat.
  2. Jakarta Barat's kecamatan baselines were scaled so their sum matches
     this anchor.
  3. The other four cities (no equivalent public dataset was found for
     them — see the adapter docstring) were scaled by population ratio
     relative to Jakarta Barat, using each city's total
     population_estimate in seed_data.py.
  4. Sanity check: the resulting city ranking (Jaktim > Jaksel > Jakbar >
     Jakut > Jakpus) matches the independently-reported 2019-2022 ranking
     from Databoks/SIPSN exactly, which is a reasonable secondary signal
     that the population-proportional approach is sound even without
     kecamatan-level ground truth for the other four cities.
  5. The real data's own 2012-2015 CAGR (1.59%/year) was checked against
     this generator's pre-existing annual trend assumption (1.5%/year,
     see trend_mult below) — they're close enough that the existing
     trend rate was kept as-is rather than adjusted.
This calibration sets the *baseline* level only. The actual daily output
(after seasonality, event multipliers, weekend effects, and trend) will
run higher than the raw baseline sum on average — event multipliers in
particular are not small perturbations (national holidays, Idul Fitri,
etc. carry multipliers up to 2.8x) and are applied on most of the
calendar, not just the exact holiday date, per proposal design. This is
expected and intentional, not a calibration error — see
_event_multiplier_for_date's docstring for why Car Free Day specifically
needed a narrower window than the rare-event dates it originally shared
logic with.

Statistical design:
  - Annual seasonality: dry season (Jun-Sep) baseline, wet season (Dec-Mar)
    organic-waste uplift correlated with rainfall (per proposal's own claim
    that "heavy rainfall periods further alter organic waste dynamics")
  - Weekly seasonality: weekend uplift (more household activity/consumption)
  - Event multipliers: applied from EVENT_TYPE_CONFIG + KNOWN_NATIONAL_EVENTS,
    matching the exact multiplier semantics used elsewhere in this codebase
  - Kecamatan heterogeneity: commercial/dense districts (Tanah Abang,
    Cengkareng) get higher variance; residential ones are steadier
  - Autocorrelated noise (AR(1)) so day-to-day volume isn't independently
    random — real waste generation has momentum (a heavy day is often
    followed by a slightly heavy day, e.g. collection backlog)
  - A slow upward trend (~1.5%/year) matching the proposal's cited KLHK
    finding that national MSW volumes are on an upward trajectory, and
    cross-checked against the real Jakarta Barat data's own 2012-2015
    CAGR (1.59%/year) — see calibration note above
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import date, timedelta

from app.ml.data.seed_data import EVENT_TYPE_CONFIG, KECAMATAN, KNOWN_NATIONAL_EVENTS_2026


@dataclass
class SyntheticDayRecord:
    record_date: date
    kecamatan_id: str
    volume_tonnes: float
    temp_max_celsius: float
    rainfall_mm: float


def _is_wet_season(d: date) -> bool:
    return d.month in (11, 12, 1, 2, 3)


def _seasonal_factor(d: date) -> float:
    """Smooth annual cycle peaking in wet-season months."""
    # Shift sine so peak lands around January (day-of-year ~15), trough ~July
    day_of_year = d.timetuple().tm_yday
    return 1.0 + 0.10 * math.sin(2 * math.pi * (day_of_year - 15) / 365.25 + math.pi / 2)


def _weather_for_date(d: date, rng: random.Random) -> tuple[float, float]:
    """Synthetic BMKG-like daily temp max (C) and rainfall (mm)."""
    if _is_wet_season(d):
        temp = rng.gauss(30.5, 1.4)
        rainfall = max(0.0, rng.gauss(14.0, 12.0))
        if rng.random() < 0.12:  # occasional heavy rain day
            rainfall += rng.uniform(30, 70)
    else:
        temp = rng.gauss(32.8, 1.2)
        rainfall = max(0.0, rng.gauss(3.0, 5.0))
        if rng.random() < 0.04:
            rainfall += rng.uniform(15, 40)
    return round(temp, 1), round(rainfall, 1)


def _event_multiplier_for_date(d: date, events_by_date: dict[str, list[dict]]) -> float:
    """
    Max multiplier from any event affecting d.

    Most events (national holidays, Idul Fitri, New Year's Eve, etc.) are
    rare/annual, so a +/-2 day window is realistic — people travel and
    generate elevated waste a couple of days before/after the date itself
    (mirrors old data.js logic). Car Free Day ("cfd") is different: it's a
    weekly recurring event (every Sunday), so applying the same +/-2 day
    window would spread its effect across ~5 days/week (Fri-Mon), making
    the majority of the year "elevated" and silently inflating the annual
    average far above baseline_tonnes. CFD is therefore checked at exactly
    its own date (offset 0) only, not the wider window used for rare
    events.
    """
    max_mult = 1.0
    for offset in range(-2, 3):
        check = (d + timedelta(days=offset)).isoformat()
        for ev in events_by_date.get(check, []):
            if ev["type"] == "cfd" and offset != 0:
                continue  # CFD only applies on its exact date, not the +/-2 day window
            cfg = EVENT_TYPE_CONFIG.get(ev["type"])
            if cfg:
                max_mult = max(max_mult, cfg["multiplier"])
    return max_mult


def _build_events_index(start: date, end: date) -> dict[str, list[dict]]:
    """
    Index known national events by date, plus recurring Car Free Day
    (every Sunday on Jl. Sudirman — a real, standing DKI Jakarta program)
    across the full historical window.
    """
    index: dict[str, list[dict]] = {}

    def add(d_str: str, ev: dict) -> None:
        index.setdefault(d_str, []).append(ev)

    for ev in KNOWN_NATIONAL_EVENTS_2026:
        add(ev["date"], ev)

    # Recurring Car Free Day: every Sunday, real standing DKI program
    cur = start
    while cur <= end:
        if cur.weekday() == 6:  # Sunday
            add(cur.isoformat(), {"date": cur.isoformat(), "type": "cfd", "name": "Car Free Day"})
        cur += timedelta(days=1)

    # Approximate recurring national holidays for years before 2026 by
    # reusing month/day of the 2026 fixed-date entries (non-Hijri ones only,
    # since Hijri dates shift ~11 days/year and would be wrong if reused).
    fixed_gregorian = [e for e in KNOWN_NATIONAL_EVENTS_2026 if e["type"] in ("new_year", "national_h") and "estimasi" not in e["name"]]
    for year in range(start.year, end.year + 1):
        for ev in fixed_gregorian:
            orig = date.fromisoformat(ev["date"])
            try:
                shifted = orig.replace(year=year)
            except ValueError:
                continue
            if start <= shifted <= end:
                add(shifted.isoformat(), {**ev, "date": shifted.isoformat()})

    return index


def generate_synthetic_history(
    start: date,
    end: date,
    seed: int = 42,
) -> list[SyntheticDayRecord]:
    """
    Generate one volume record per kecamatan per day across [start, end],
    plus one citywide weather record per day (weather is returned embedded
    per-record for convenience; caller should dedupe by date when writing
    to the weather_records table).
    """
    rng = random.Random(seed)
    events_index = _build_events_index(start, end)

    records: list[SyntheticDayRecord] = []
    # Per-kecamatan AR(1) noise state, so daily fluctuations have momentum
    ar_state: dict[str, float] = {k["id"]: 0.0 for k in KECAMATAN}
    ar_phi = 0.35  # autocorrelation strength

    n_days = (end - start).days + 1
    total_days_for_trend = max(n_days, 1)

    cur = start
    day_index = 0
    while cur <= end:
        temp, rainfall = _weather_for_date(cur, rng)
        seasonal = _seasonal_factor(cur)
        event_mult = _event_multiplier_for_date(cur, events_index)
        is_weekend = cur.weekday() >= 5
        weekend_mult = 1.08 if is_weekend else 1.0
        # slow upward trend: ~1.5%/year compounded across the window
        trend_mult = (1.015) ** (day_index / 365.25)
        # rain correlation: heavier rain -> modest organic-waste uplift (proposal's own claim)
        rain_mult = 1.0 + min(rainfall / 400.0, 0.06)

        for kec in KECAMATAN:
            # commercial/dense districts swing harder on events; residential steadier
            local_volatility = 0.10 if kec["baseline_tonnes"] > 250 else 0.06
            ar_state[kec["id"]] = ar_phi * ar_state[kec["id"]] + rng.gauss(0, local_volatility)
            local_noise_mult = 1.0 + ar_state[kec["id"]]

            volume = (
                kec["baseline_tonnes"]
                * seasonal
                * event_mult
                * weekend_mult
                * trend_mult
                * rain_mult
                * local_noise_mult
            )
            volume = max(volume, kec["baseline_tonnes"] * 0.3)  # floor: never near-zero

            records.append(
                SyntheticDayRecord(
                    record_date=cur,
                    kecamatan_id=kec["id"],
                    volume_tonnes=round(volume, 2),
                    temp_max_celsius=temp,
                    rainfall_mm=rainfall,
                )
            )

        cur += timedelta(days=1)
        day_index += 1

    return records
