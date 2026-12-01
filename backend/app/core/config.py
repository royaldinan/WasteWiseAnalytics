"""
Centralized application configuration.

All environment-dependent values live here and are read from environment
variables / .env at process start. Nothing below is hardcoded to a specific
cloud provider — this file is what makes the app portable across AWS, GCP,
DigitalOcean, or on-prem DLH infrastructure per proposal section 5.5.
"""
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App identity ---
    APP_NAME: str = "WasteWise Analytics API"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: Literal["development", "staging", "production"] = "development"
    API_V1_PREFIX: str = "/api/v1"

    # --- Security ---
    SECRET_KEY: str = Field(
        default="CHANGE_ME_INSECURE_DEV_KEY_DO_NOT_USE_IN_PRODUCTION",
        description="Used to sign JWTs. MUST be overridden via env var in staging/production.",
    )
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 12  # 12h shift-length sessions for planners
    ALGORITHM: str = "HS256"

    # --- CORS ---
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    # --- Database ---
    DATABASE_URL: str = "postgresql://wastewise:wastewise_dev@localhost:5432/wastewise"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20

    # --- Redis (rate limiting / caching / job locks) ---
    REDIS_URL: str = "redis://localhost:6379/0"

    # --- External data sources (proposal section 5.4) ---
    # BMKG_API_BASE_URL / BMKG_ALERT_BASE_URL below were fetched live and
    # confirmed working during this integration pass (see
    # docs/DATA_INTEGRATION.md item #1 for the verification transcript) —
    # these are no longer "assumed", unlike the previous revision of this
    # file. The two BMKG products live on different domains, hence two
    # separate base URLs rather than one with different paths:
    #   - api.bmkg.go.id/publik  -> prakiraan-cuaca (3-day/3-hourly forecast, JSON)
    #   - www.bmkg.go.id         -> alerts/nowcast (0-6h severe-weather CAP/XML)
    BMKG_API_BASE_URL: str = "https://api.bmkg.go.id/publik"
    BMKG_ALERT_BASE_URL: str = "https://www.bmkg.go.id"
    # SIPSN remains an HTML dashboard, not a JSON API — see sipsn_adapter.py's
    # docstring, unchanged by this pass. The real integration path for SIPSN
    # is the manual Excel/CSV download workflow that already calibrates
    # seed_data.py's baseline_tonnes, not a live REST call.
    SIPSN_BASE_URL: str = "https://sipsn.kemenlh.go.id"

    # Toggle: when False, ingestion jobs use the synthetic generator instead of
    # live HTTP calls. Flip to True only after confirming endpoints in
    # docs/DATA_INTEGRATION.md. Prevents an unverified integration from
    # silently corrupting production forecasts.
    USE_LIVE_DATA_SOURCES: bool = False

    # --- Operational benchmarks (proposal sections 2.1, 5.3, 6.4) ---
    WORKER_HOUR_RATE_TONNES: float = 1.8       # tonnes handled per worker-hour
    TRUCK_CAPACITY_TONNES: float = 6.0          # tonnes per truck per trip
    TRUCK_TRIPS_PER_DAY: int = 2
    TPS_CAPACITY_TONNES_PER_DAY: float = 150.0  # tonnes per TPS facility per day
    EVENT_WASTE_KG_PER_PERSON: float = 0.35     # kg waste per attendee at events
    BASELINE_DAILY_TONNES: float = 8200.0       # Jakarta citywide MSW baseline

    # --- Model / forecasting ---
    FORECAST_MIN_HORIZON_DAYS: int = 7
    FORECAST_MAX_HORIZON_DAYS: int = 30
    MODEL_ARTIFACT_DIR: str = "/app/ml_artifacts"
    TARGET_RMSE: float = 0.15       # proposal objective ceiling
    BENCHMARK_RMSE: float = 0.147   # Prasetiyo et al. 2023 benchmark
    RETRAIN_CRON_DAY_OF_MONTH: int = 1  # monthly retrain per section 5.5

    # --- Rate limiting ---
    RATE_LIMIT_DEFAULT: str = "200/minute"
    RATE_LIMIT_SIMULATOR: str = "60/minute"


@lru_cache
def get_settings() -> Settings:
    return Settings()
