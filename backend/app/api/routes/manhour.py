"""
Man-hour & fleet requirements panel — proposal section 2.1 output (4):
"man-hour requirements panel estimating workforce hours per kecamatan per
day (benchmark: 1.8 tonnes/worker-hour per DLH standards)". Fleet sizing
follows the same forecast volume using truck capacity x trips/day (config:
TRUCK_CAPACITY_TONNES, TRUCK_TRIPS_PER_DAY), so planners get workforce and
vehicle numbers together for a single operational day.

Mirrors forecast.py's exact model-loading / history-seeding pattern so the
numbers shown here are always consistent with /forecast and /heatmap for
the same date.

GET /api/v1/manhour?target_date=2026-07-10
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_current_user
from app.db.models import Kecamatan, User, WasteRecord
from app.db.session import get_db
from app.ml.inference import attach_confidence_intervals, generate_forecast
from app.ml.registry import NoActiveModelError, get_active_model
from app.schemas import ManHourPanelResponse, ManHourPanelRow

router = APIRouter(prefix="/manhour", tags=["manhour"])
settings = get_settings()


@router.get("", response_model=ManHourPanelResponse)
def get_manhour_panel(
    target_date: date = Query(default_factory=lambda: date.today() + timedelta(days=1)),
    municipality_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> ManHourPanelResponse:
    try:
        model, metrics, prophet_effects = get_active_model(db)
    except NoActiveModelError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    lookback_start = target_date - timedelta(days=60)
    waste_rows = db.execute(
        select(WasteRecord.kecamatan_id, WasteRecord.record_date, WasteRecord.volume_tonnes).where(
            WasteRecord.record_date >= lookback_start, WasteRecord.record_date < target_date
        )
    ).all()
    if not waste_rows:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No historical waste data available to seed forecast — run ingestion first.",
        )
    waste_df = pd.DataFrame(waste_rows, columns=["kecamatan_id", "record_date", "volume_tonnes"])

    points = generate_forecast(
        model=model,
        historical_waste=waste_df,
        prophet_effects_by_kecamatan=prophet_effects,
        start_date=target_date,
        horizon_days=1,
    )
    points = attach_confidence_intervals(points, metrics.get("cv_fold_scores", []))
    day_points = [p for p in points if p.forecast_date == target_date]

    kecamatan_stmt = select(Kecamatan)
    if municipality_id:
        kecamatan_stmt = kecamatan_stmt.where(Kecamatan.municipality_id == municipality_id)
    kecamatan_lookup = {k.id: k for k in db.execute(kecamatan_stmt).scalars().all()}
    if not kecamatan_lookup:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Kecamatan reference table is empty — run scripts/seed_db.py first.",
        )

    truck_daily_capacity = settings.TRUCK_CAPACITY_TONNES * settings.TRUCK_TRIPS_PER_DAY

    rows: list[ManHourPanelRow] = []
    for p in day_points:
        k = kecamatan_lookup.get(p.kecamatan_id)
        if k is None:
            continue
        worker_hours = round(p.predicted_volume_tonnes / settings.WORKER_HOUR_RATE_TONNES, 1)
        trucks_required = (
            math.ceil(p.predicted_volume_tonnes / truck_daily_capacity) if truck_daily_capacity > 0 else 0
        )
        rows.append(
            ManHourPanelRow(
                kecamatan_id=p.kecamatan_id,
                kecamatan_name=k.name,
                municipality_id=k.municipality_id,
                forecast_date=p.forecast_date,
                predicted_volume_tonnes=p.predicted_volume_tonnes,
                worker_hours_required=worker_hours,
                trucks_required=trucks_required,
                risk_level=p.risk_level,
            )
        )

    rows.sort(key=lambda r: r.predicted_volume_tonnes, reverse=True)

    return ManHourPanelResponse(
        forecast_date=target_date,
        rate_tonnes_per_worker_hour=settings.WORKER_HOUR_RATE_TONNES,
        truck_capacity_tonnes=settings.TRUCK_CAPACITY_TONNES,
        truck_trips_per_day=settings.TRUCK_TRIPS_PER_DAY,
        rows=rows,
        total_worker_hours=round(sum(r.worker_hours_required for r in rows), 1),
        total_trucks=sum(r.trucks_required for r in rows),
    )
