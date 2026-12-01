"""Pydantic (v2) schemas — API contracts between backend and frontend."""
from datetime import date, datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.db.models import UserRole


class RiskLevelEnum(str, Enum):
    normal = "normal"
    medium = "medium"
    high = "high"
    critical = "critical"


# ---------- Reference data ----------

class MunicipalityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    color_hex: str


class KecamatanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    municipality_id: str
    latitude: float
    longitude: float
    baseline_tonnes: float


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    # str, not UUID: this schema serves two different id shapes depending on
    # caller — app/api/routes/events.py passes str(EventCalendarEntry.id)
    # (a real DB UUID stringified), while app/api/routes/forecast.py builds
    # events on the fly from the static KNOWN_NATIONAL_EVENTS_2026 calendar
    # and gives them a deterministic slug id like "national_h-2026-07-16"
    # (type-date, not a UUID). Typing this as UUID rejected every slug id,
    # which only surfaced once a forecast horizon's date range actually
    # crossed a calendar event — e.g. horizon_days=7 starting today doesn't
    # reach the next event, but 14/30 do, hence "works at 7d, breaks at
    # 14d/30d" rather than failing consistently.
    id: str
    event_date: date
    event_type: str
    name: str
    location: str | None
    estimated_footfall: int | None
    risk_source: str


class EventCreate(BaseModel):
    """POST /events body — planner/admin registers an ad-hoc crowd event."""
    event_date: date
    event_type: str
    name: str
    location: str | None = None
    affected_kecamatan_id: str | None = None
    estimated_footfall: int | None = Field(default=None, ge=0)
    risk_source: str = "organiser_estimate"


# ---------- Forecast ----------

class ForecastPointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    kecamatan_id: str
    kecamatan_name: str
    municipality_id: str
    forecast_date: date
    predicted_volume_tonnes: float
    ci_lower_tonnes: float
    ci_upper_tonnes: float
    risk_level: RiskLevelEnum
    demand_multiplier: float


class DailyForecastOut(BaseModel):
    """One day's citywide forecast: aggregate + per-kecamatan breakdown."""
    forecast_date: date
    day_of_week: str
    is_weekend: bool
    total_volume_tonnes: float
    citywide_risk_level: RiskLevelEnum
    demand_multiplier: float
    active_events: list[EventOut]
    kecamatan: list[ForecastPointOut]


class ForecastRunMeta(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID  # ForecastRun.id is a UUID primary key
    run_at: datetime
    horizon_days: int
    model_version: str
    rmse: float
    mae: float
    r2: float
    n_features: int
    n_training_samples: int
    training_data_source: str
    target_rmse: float = Field(description="Objective ceiling from proposal (0.15)")
    benchmark_rmse: float = Field(description="Prasetiyo et al. 2023 reference (0.147)")


class ForecastResponse(BaseModel):
    meta: ForecastRunMeta
    days: list[DailyForecastOut]


class HeatmapCellOut(BaseModel):
    kecamatan_id: str
    kecamatan_name: str
    municipality_id: str
    latitude: float
    longitude: float
    predicted_volume_tonnes: float
    risk_level: RiskLevelEnum
    demand_multiplier: float


class HeatmapResponse(BaseModel):
    forecast_date: date
    cells: list[HeatmapCellOut]


# ---------- Man-hour / fleet panel ----------

class ManHourPanelRow(BaseModel):
    kecamatan_id: str
    kecamatan_name: str
    municipality_id: str
    forecast_date: date
    predicted_volume_tonnes: float
    worker_hours_required: float
    trucks_required: int
    risk_level: RiskLevelEnum


class ManHourPanelResponse(BaseModel):
    forecast_date: date
    rate_tonnes_per_worker_hour: float
    truck_capacity_tonnes: float
    truck_trips_per_day: int
    rows: list[ManHourPanelRow]
    total_worker_hours: float
    total_trucks: int


# ---------- Simulator ----------

class SimulatorRequest(BaseModel):
    event_type: str = Field(examples=["concert"])
    crowd_size: int = Field(gt=0, le=10_000_000)
    duration_hours: int = Field(gt=0, le=72)
    location_scope: str = Field(description="kecamatan id or 'citywide'", examples=["citywide"])
    risk_source: str = Field(
        default="public_calendar",
        description="public_calendar | verified_permit | organiser_estimate",
    )


class SimulatorResponse(BaseModel):
    event_label: str
    event_waste_tonnes: float
    baseline_impact_tonnes: float
    total_additional_tonnes: float
    total_day_volume_tonnes: float
    risk_level: RiskLevelEnum
    worker_hours_required: float
    temporary_workers_recommended: int
    trucks_required: int
    standby_trucks_recommended: int
    tps_facilities_required: int
    overflow_trucks_recommended: int
    calculation_basis: str
    logged_at: datetime


# ---------- Auth ----------

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID  # User.id is a UUID primary key
    email: str
    full_name: str
    role: str


class UserLogin(BaseModel):
    email: str
    password: str


class UserCreate(BaseModel):
    """POST /auth/users body — admin-only account creation.

    Deliberately excludes `role` from having a hard requirement (defaults to
    planner) since most admin-created accounts are DLH planners, not admins;
    an admin who wants to create another admin passes role explicitly.
    """
    email: str
    password: str = Field(min_length=8)
    full_name: str
    role: UserRole = UserRole.planner


# ---------- System / health ----------

class HealthOut(BaseModel):
    status: str
    environment: str
    database_connected: bool
    active_model_version: str | None
    active_model_rmse: float | None
    last_ingestion_at: datetime | None
    live_data_sources_enabled: bool
    # Static, non-DB-dependent description of what the synthetic generator's
    # baseline is calibrated against — see seed_data.py's module docstring
    # for the full methodology and source citations. This does NOT change
    # `live_data_sources_enabled` or `training_data_source` (still correctly
    # "synthetic") — it surfaces the separate, true fact that the baseline
    # level itself now rests on multi-year official DLH figures plus SIPSN
    # 2025 rather than a single old datapoint, so a reviewer sees both facts
    # distinctly instead of one blanket "synthetic" label implying no
    # official basis at all.
    baseline_calibration_source: str = (
        "DLH DKI Jakarta, DIKPLHD Buku 2 (2022-2024 editions), official "
        "city-level timbulan sampah, 3-year average 2021-2023, averaged "
        "with SIPSN 2025 city-level figures"
    )


class DataSourceStatus(BaseModel):
    name: str
    connected: bool
    last_synced_at: datetime | None
    mode: str  # 'live' | 'synthetic'
    # status_label/status_tone let a deployment's actual mode (see `mode`
    # above, unchanged) render as an accurate, calm status rather than a
    # raw connectivity failure when synthetic mode is the intended state —
    # see the docstring on GET /health/sources in routes/health.py.
    status_label: str
    status_tone: Literal["positive", "info", "neutral"]
    detail: str
