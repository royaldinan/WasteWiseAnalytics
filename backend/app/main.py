"""
WasteWise Analytics — FastAPI application entrypoint.

Proposal section 5.1: "Backend API — Flask or FastAPI exposing RESTful
JSON prediction endpoints." This is that layer: assembles all 10 routers
(auth, forecast, heatmap, manhour, simulator, events, reference, export,
health, retrain) behind a single API_V1_PREFIX, wires CORS for the
React.js frontend (section 5.1), rate limiting (section 5.5: "The backend
API implements standard HTTPS encryption and rate limiting"), and starts
the monthly retrain scheduler (section 5.5) on app startup.

Run with: uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api.routes import (
    auth,
    events,
    export,
    forecast,
    health,
    heatmap,
    manhour,
    reference,
    retrain,
    simulator,
)
from app.core.config import get_settings
from app.core.limiter import limiter
from app.ml.training.scheduler import start_scheduler, stop_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("wastewise.main")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info(
        "Starting %s v%s (environment=%s, live_data_sources=%s)",
        settings.APP_NAME, settings.APP_VERSION, settings.ENVIRONMENT, settings.USE_LIVE_DATA_SOURCES,
    )
    if settings.ENVIRONMENT == "production" and settings.SECRET_KEY == "CHANGE_ME_INSECURE_DEV_KEY_DO_NOT_USE_IN_PRODUCTION":
        logger.warning(
            "SECRET_KEY appears to be a default/placeholder value in a production environment — "
            "set a strong SECRET_KEY via environment variable before real deployment."
        )
    start_scheduler()
    yield
    # Shutdown
    stop_scheduler()
    logger.info("WasteWise Analytics API shut down cleanly.")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "AI-powered waste volume prediction for DLH DKI Jakarta — 7-30 day kecamatan-level "
        "forecasts from an XGBoost + Prophet ensemble, integrating historical MSW data, "
        "BMKG weather, and Jakarta's public event calendar."
    ),
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Without this, Content-Disposition (needed to read the export
    # filename in JS) and the custom X-Model-Version/X-Row-Count headers
    # from export.py are invisible to frontend fetch/axios code whenever
    # frontend and backend are served from different origins — the browser
    # only exposes a small "safe" default set otherwise. Harmless when
    # same-origin (current localhost/nginx-proxy setup), but needed the
    # moment that changes.
    expose_headers=["Content-Disposition", "X-Model-Version", "X-Row-Count"],
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """
    Flattens Pydantic's default nested error format into something a
    non-Python frontend dev can read directly off the response without
    digging through a `loc` array — matters here since the React frontend
    (section 5.1) is a separate codebase from this backend.
    """
    errors = [
        {"field": ".".join(str(p) for p in err["loc"] if p != "body"), "message": err["msg"]}
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": "Validation error", "errors": errors},
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """
    Last-resort catch-all so an unexpected error always returns valid JSON
    (never a bare 500 HTML page) — important for a frontend that expects
    every response, success or failure, to be parseable JSON.
    """
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error. This has been logged for investigation."},
    )


@app.get("/", tags=["root"])
def root() -> dict:
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "api_prefix": settings.API_V1_PREFIX,
        "case_provider": "DLH DKI Jakarta",
    }


# --- Mount routers ---
# health has no auth dependency by design (infra probes) — mounted first
# so its simplicity is obvious when scanning route registration order.
app.include_router(health.router, prefix=settings.API_V1_PREFIX)
app.include_router(auth.router, prefix=settings.API_V1_PREFIX)
app.include_router(forecast.router, prefix=settings.API_V1_PREFIX)
app.include_router(heatmap.router, prefix=settings.API_V1_PREFIX)
app.include_router(manhour.router, prefix=settings.API_V1_PREFIX)

# Simulator gets its own tighter rate limit (RATE_LIMIT_SIMULATOR) applied
# at the route level inside simulator.py itself via @limiter.limit(...),
# since it's the most compute-heavy user-triggered endpoint (recalculates
# on every parameter change per proposal 2.1's "real-time" requirement).
app.include_router(simulator.router, prefix=settings.API_V1_PREFIX)

app.include_router(events.router, prefix=settings.API_V1_PREFIX)
app.include_router(reference.router, prefix=settings.API_V1_PREFIX)
app.include_router(export.router, prefix=settings.API_V1_PREFIX)
app.include_router(retrain.router, prefix=settings.API_V1_PREFIX)
