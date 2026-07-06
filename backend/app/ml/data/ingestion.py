"""
Ingestion orchestrator.

Single entry point (`run_ingestion`) used by both the manual seed script
(scripts/seed_db.py) and the monthly retrain scheduler
(app/ml/training/scheduler.py). Routes to live adapters or the synthetic
generator based on `settings.USE_LIVE_DATA_SOURCES` — every other part of
the codebase (training, API, frontend) is written against the same
WasteRecord/WeatherRecord/EventCalendarEntry tables regardless of which
path populated them, so flipping the flag is the only change needed to go
from synthetic to live.

See docs/DATA_INTEGRATION.md for the manual verification checklist to run
before flipping USE_LIVE_DATA_SOURCES to True in production.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import EventCalendarEntry, EventRiskSource, Kecamatan, WasteRecord, WeatherRecord
from app.ml.data.adapters.bmkg_adapter import BMKGAdapter
from app.ml.data.adapters.jakarta_opendata_adapter import JakartaOpenDataAdapter
from app.ml.data.adapters.sipsn_adapter import SIPSNAdapter
from app.ml.data.ingestion_base import IngestionError
from app.ml.data.seed_data import KNOWN_NATIONAL_EVENTS_2026
from app.ml.data.synthetic_generator import generate_synthetic_history

logger = logging.getLogger("wastewise.ingestion")

settings = get_settings()


class IngestionResult:
    def __init__(self):
        self.mode: str = "synthetic"
        self.waste_rows_written: int = 0
        self.weather_rows_written: int = 0
        self.event_rows_written: int = 0
        self.errors: list[str] = []
        self.warnings: list[str] = []


def seed_reference_calendar(db: Session) -> int:
    """
    Load the fixed/known national event calendar (proposal: 'Fully
    deterministic for national holidays') into event_calendar. Idempotent —
    skips dates already present.
    """
    written = 0
    for ev in KNOWN_NATIONAL_EVENTS_2026:
        ev_date = date.fromisoformat(ev["date"])
        exists = db.execute(
            select(EventCalendarEntry).where(
                EventCalendarEntry.event_date == ev_date,
                EventCalendarEntry.name == ev["name"],
            )
        ).scalar_one_or_none()
        if exists:
            continue
        db.add(
            EventCalendarEntry(
                event_date=ev_date,
                event_type=ev["type"],
                name=ev["name"],
                location=ev.get("location"),
                estimated_footfall=None,
                risk_source=EventRiskSource.public_calendar,
                source="dki_calendar",
            )
        )
        written += 1
    db.commit()
    return written


def run_synthetic_ingestion(db: Session, start: date, end: date, seed: int = 42) -> IngestionResult:
    """Populate waste_records + weather_records from the synthetic generator."""
    result = IngestionResult()
    result.mode = "synthetic"

    records = generate_synthetic_history(start, end, seed=seed)
    logger.info("Generated %d synthetic day/kecamatan records", len(records))

    seen_weather_dates: set[date] = set()
    waste_batch: list[WasteRecord] = []
    weather_batch: list[WeatherRecord] = []

    for rec in records:
        waste_batch.append(
            WasteRecord(
                kecamatan_id=rec.kecamatan_id,
                record_date=rec.record_date,
                volume_tonnes=rec.volume_tonnes,
                source="synthetic",
            )
        )
        if rec.record_date not in seen_weather_dates:
            weather_batch.append(
                WeatherRecord(
                    record_date=rec.record_date,
                    temp_max_celsius=rec.temp_max_celsius,
                    rainfall_mm=rec.rainfall_mm,
                    source="synthetic",
                )
            )
            seen_weather_dates.add(rec.record_date)

    # Bulk upsert-ish: delete existing rows in range for a clean re-seed, then insert.
    db.query(WasteRecord).filter(
        WasteRecord.record_date >= start, WasteRecord.record_date <= end
    ).delete(synchronize_session=False)
    db.query(WeatherRecord).filter(
        WeatherRecord.record_date >= start, WeatherRecord.record_date <= end
    ).delete(synchronize_session=False)
    db.commit()

    db.bulk_save_objects(waste_batch)
    db.bulk_save_objects(weather_batch)
    db.commit()

    result.waste_rows_written = len(waste_batch)
    result.weather_rows_written = len(weather_batch)
    result.event_rows_written = seed_reference_calendar(db)
    return result


def run_live_ingestion(db: Session, start: date, end: date) -> IngestionResult:
    """
    Attempt live ingestion from BMKG / data.jakarta.go.id / SIPSN.

    Deliberately does NOT fall back to synthetic data on partial failure —
    that would silently blend fake and real numbers in one training set.
    Instead each source's failure is recorded in result.errors, and the
    caller (scheduler / seed script) decides whether to abort or proceed
    with whichever sources succeeded, based on docs/DATA_INTEGRATION.md
    guidance ("do not retrain on a partial live pull without review").
    """
    result = IngestionResult()
    result.mode = "live"

    weather_points = []
    try:
        with BMKGAdapter(settings.BMKG_API_BASE_URL, settings.BMKG_STATION_JAKARTA) as bmkg:
            weather_points = bmkg.fetch_forecast_window()
    except IngestionError as exc:
        logger.error("BMKG ingestion failed: %s", exc)
        result.errors.append(str(exc))

    for wp in weather_points:
        existing = db.execute(
            select(WeatherRecord).where(WeatherRecord.record_date == wp.record_date)
        ).scalar_one_or_none()
        if existing:
            existing.temp_max_celsius = wp.temp_max_celsius
            existing.rainfall_mm = wp.rainfall_mm
            existing.source = "bmkg"
        else:
            db.add(
                WeatherRecord(
                    record_date=wp.record_date,
                    temp_max_celsius=wp.temp_max_celsius,
                    rainfall_mm=wp.rainfall_mm,
                    source="bmkg",
                )
            )
        result.weather_rows_written += 1
    db.commit()

    try:
        with JakartaOpenDataAdapter(settings.JAKARTA_OPENDATA_BASE_URL) as jkt:
            raw_rows = jkt.fetch_kecamatan_monthly()
            result.warnings.append(
                f"Fetched {len(raw_rows)} raw rows from data.jakarta.go.id but "
                "column mapping to (kecamatan_id, record_date, volume_tonnes) is "
                "NOT yet implemented — see docs/DATA_INTEGRATION.md item #3. "
                "No waste_records rows written from this source in this run."
            )
    except IngestionError as exc:
        logger.error("data.jakarta.go.id ingestion failed: %s", exc)
        result.errors.append(str(exc))

    try:
        with SIPSNAdapter(settings.SIPSN_BASE_URL) as sipsn:
            sipsn.fetch_regional_summary()
    except IngestionError as exc:
        logger.warning("SIPSN ingestion failed (non-critical, calibration-only): %s", exc)
        result.warnings.append(str(exc))

    result.event_rows_written = seed_reference_calendar(db)
    return result


def run_ingestion(
    db: Session,
    start: date | None = None,
    end: date | None = None,
    seed: int = 42,
) -> IngestionResult:
    """
    Main entry point. Historical window defaults to 2018-01-01 through
    yesterday (so training always has a complete "yesterday" as the most
    recent label) when not specified.
    """
    start = start or date(2018, 1, 1)
    end = end or (date.today() - timedelta(days=1))

    if settings.USE_LIVE_DATA_SOURCES:
        logger.info("USE_LIVE_DATA_SOURCES=True — attempting live ingestion")
        return run_live_ingestion(db, start, end)

    logger.info("USE_LIVE_DATA_SOURCES=False — using synthetic generator")
    return run_synthetic_ingestion(db, start, end, seed=seed)


def ensure_kecamatan_seeded(db: Session) -> bool:
    """Guard used by scripts before running ingestion — waste FK requires kecamatan to exist first."""
    count = db.execute(select(Kecamatan)).scalars().first()
    return count is not None
