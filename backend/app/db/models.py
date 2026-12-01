"""
Core ORM models.

Schema mirrors the proposal's data model directly:
  - Kecamatan: the 44 administrative districts (spatial granularity, section 4.1)
  - WasteRecord: historical MSW volumes (SIPSN / data.jakarta.go.id, section 5.4)
  - WeatherRecord: BMKG daily temp/rainfall (section 5.4)
  - EventCalendarEntry: DKI Pemprov + Keppres event calendar (section 5.4)
  - ForecastRun: one XGBoost+Prophet ensemble run and its metrics (section 5.3)
  - ForecastPoint: per-kecamatan per-date prediction belonging to a ForecastRun
  - SimulatorLog: audit trail of crowd-event simulator queries (section 2.1)
  - User: DLH planner accounts
"""
import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


class RiskLevel(str, enum.Enum):
    normal = "normal"
    medium = "medium"
    high = "high"
    critical = "critical"


class EventRiskSource(str, enum.Enum):
    """How confident we are in an event's crowd-magnitude figure."""
    public_calendar = "public_calendar"      # DKI/Keppres official listing
    verified_permit = "verified_permit"      # formal crowd permit on file
    organiser_estimate = "organiser_estimate"  # unverified estimate


class Municipality(Base):
    __tablename__ = "municipalities"

    id: Mapped[str] = mapped_column(String(20), primary_key=True)  # e.g. "jaksel"
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    color_hex: Mapped[str] = mapped_column(String(7), default="#2563EB")

    kecamatan: Mapped[list["Kecamatan"]] = relationship(back_populates="municipality")


class Kecamatan(Base):
    __tablename__ = "kecamatan"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)  # e.g. "kebayoran_baru"
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    municipality_id: Mapped[str] = mapped_column(ForeignKey("municipalities.id"), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_tonnes: Mapped[float] = mapped_column(Float, nullable=False)
    population_estimate: Mapped[int | None] = mapped_column(Integer, nullable=True)

    municipality: Mapped["Municipality"] = relationship(back_populates="kecamatan")
    waste_records: Mapped[list["WasteRecord"]] = relationship(back_populates="kecamatan")
    forecast_points: Mapped[list["ForecastPoint"]] = relationship(back_populates="kecamatan")


class WasteRecord(Base):
    """
    Historical MSW volume — one row per kecamatan per day.

    In production this table is populated by the ingestion pipeline in
    app/ml/data/ingestion.py from SIPSN / data.jakarta.go.id. Until
    USE_LIVE_DATA_SOURCES is verified True (see docs/DATA_INTEGRATION.md),
    it is populated by the synthetic historical generator so the rest of
    the system (training, API, frontend) has a real, consistent dataset
    to run against end-to-end.
    """
    __tablename__ = "waste_records"
    __table_args__ = (UniqueConstraint("kecamatan_id", "record_date", name="uq_waste_kec_date"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    kecamatan_id: Mapped[str] = mapped_column(ForeignKey("kecamatan.id"), nullable=False, index=True)
    record_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    volume_tonnes: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(30), default="synthetic")  # 'synthetic' | 'sipsn' | 'jakarta_opendata'
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    kecamatan: Mapped["Kecamatan"] = relationship(back_populates="waste_records")


class WeatherRecord(Base):
    """Daily BMKG weather — citywide (station-level), joined by date."""
    __tablename__ = "weather_records"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    record_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False, index=True)
    temp_max_celsius: Mapped[float] = mapped_column(Float, nullable=False)
    rainfall_mm: Mapped[float] = mapped_column(Float, nullable=False)
    # True if BMKG's CAP nowcast feed had an active Extreme/Severe-severity,
    # Jakarta-relevant alert covering this record_date at ingestion time —
    # see has_high_severity_jakarta_alert() in bmkg_adapter.py, which is
    # what sets this in run_live_ingestion() (app/ml/data/ingestion.py).
    # Always False for synthetic-mode rows (no alert data exists there);
    # not the same signal as rainfall_mm, since BMKG's forecast API
    # (temp/rainfall) and its nowcast alert feed (this flag) are two
    # different products on two different hosts — a day can have heavy
    # rainfall_mm with no active alert, or an alert with a lighter
    # forecast rainfall reading, since alerts are BMKG's own short-range
    # (0-6h) severe-weather judgment, not derived from the forecast
    # numbers in this same row.
    weather_risk_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str] = mapped_column(String(30), default="synthetic")  # 'synthetic' | 'bmkg'
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class EventCalendarEntry(Base):
    """
    Public event / holiday calendar entries used as XGBoost features
    (proposal section 4.1 — the core differentiator) and shown in the
    dashboard's event overlay.
    """
    __tablename__ = "event_calendar"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    event_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)  # keys into EVENT_TYPE_CONFIG
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[str] = mapped_column(String(200), nullable=True)
    affected_kecamatan_id: Mapped[str | None] = mapped_column(ForeignKey("kecamatan.id"), nullable=True)
    estimated_footfall: Mapped[int | None] = mapped_column(Integer, nullable=True)
    risk_source: Mapped[EventRiskSource] = mapped_column(
        Enum(EventRiskSource), default=EventRiskSource.public_calendar
    )
    source: Mapped[str] = mapped_column(String(30), default="dki_calendar")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ForecastRun(Base):
    """
    One execution of the XGBoost + Prophet ensemble (proposal section 5.3).
    Stores model metrics so the dashboard can display real, current
    performance figures instead of a static claim.
    """
    __tablename__ = "forecast_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    run_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    model_version: Mapped[str] = mapped_column(String(50), nullable=False)
    rmse: Mapped[float] = mapped_column(Float, nullable=False)
    mae: Mapped[float] = mapped_column(Float, nullable=False)
    r2: Mapped[float] = mapped_column(Float, nullable=False)
    n_features: Mapped[int] = mapped_column(Integer, nullable=False)
    n_training_samples: Mapped[int] = mapped_column(Integer, nullable=False)
    cv_fold_scores: Mapped[dict] = mapped_column(JSONB, nullable=True)  # walk-forward CV detail
    feature_importance: Mapped[dict] = mapped_column(JSONB, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # currently served model
    training_data_source: Mapped[str] = mapped_column(String(30), default="synthetic")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    points: Mapped[list["ForecastPoint"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class ForecastPoint(Base):
    """A single kecamatan/date prediction belonging to a ForecastRun."""
    __tablename__ = "forecast_points"
    __table_args__ = (
        UniqueConstraint("run_id", "kecamatan_id", "forecast_date", name="uq_forecast_run_kec_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("forecast_runs.id"), nullable=False, index=True)
    kecamatan_id: Mapped[str] = mapped_column(ForeignKey("kecamatan.id"), nullable=False, index=True)
    forecast_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    predicted_volume_tonnes: Mapped[float] = mapped_column(Float, nullable=False)
    ci_lower_tonnes: Mapped[float] = mapped_column(Float, nullable=False)
    ci_upper_tonnes: Mapped[float] = mapped_column(Float, nullable=False)
    risk_level: Mapped[RiskLevel] = mapped_column(Enum(RiskLevel), nullable=False)
    demand_multiplier: Mapped[float] = mapped_column(Float, nullable=False)

    run: Mapped["ForecastRun"] = relationship(back_populates="points")
    kecamatan: Mapped["Kecamatan"] = relationship(back_populates="forecast_points")


class SimulatorLog(Base):
    """
    Audit trail for crowd-event simulator queries (proposal section 2.1).
    Also doubles as a feedback loop: logged organiser estimates vs. later
    verified permits can be compared to calibrate EVENT_WASTE_KG_PER_PERSON.
    """
    __tablename__ = "simulator_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    crowd_size: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    location_scope: Mapped[str] = mapped_column(String(50), nullable=False)  # kecamatan id | 'citywide'
    risk_source: Mapped[EventRiskSource] = mapped_column(Enum(EventRiskSource), nullable=False)
    result_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)


class UserRole(str, enum.Enum):
    admin = "admin"
    planner = "planner"
    viewer = "viewer"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(200), unique=True, nullable=False, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.planner)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
