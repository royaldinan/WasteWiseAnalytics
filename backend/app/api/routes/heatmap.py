"""
Heatmap endpoint — proposal section 2.1 output (1): "colour-graded
interactive heatmap across Jakarta's 44 kecamatan". Reshapes the same
recursive forecast engine used by /forecast (app/ml/inference.py), grouped
by a single target date instead of a rolling window, since the frontend's
Leaflet.js layer (proposal section 5.1) needs one value per kecamatan per
render rather than a date-nested table.

GET /api/v1/heatmap?target_date=2026-07-10
"""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.models import Kecamatan, User, WasteRecord
from app.db.session import get_db
from app.ml.inference import attach_confidence_intervals, generate_forecast
from app.ml.registry import NoActiveModelError, get_active_model
from app.schemas import HeatmapCellOut, HeatmapResponse

router = APIRouter(prefix="/heatmap", tags=["heatmap"])


@router.get("", response_model=HeatmapResponse)
def get_heatmap(
    target_date: date | None = Query(default=None, description="Defaults to tomorrow"),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> HeatmapResponse:
    target = target_date or (date.today() + timedelta(days=1))

    try:
        model, metrics, prophet_effects = get_active_model(db)
    except NoActiveModelError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    # Seed window ends the day before target, same 60-day lookback pattern as /forecast.
    lookback_start = target - timedelta(days=60)
    waste_rows = db.execute(
        select(WasteRecord.kecamatan_id, WasteRecord.record_date, WasteRecord.volume_tonnes).where(
            WasteRecord.record_date >= lookback_start, WasteRecord.record_date < target
        )
    ).all()
    if not waste_rows:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No historical waste data available to seed forecast — run ingestion first.",
        )

    import pandas as pd

    waste_df = pd.DataFrame(waste_rows, columns=["kecamatan_id", "record_date", "volume_tonnes"])

    # horizon_days=1: generate_forecast is recursive from start_date, so a
    # single-day heatmap only ever needs step 0 — asking for more days here
    # would just waste compute on predictions this endpoint discards.
    points = generate_forecast(
        model=model,
        historical_waste=waste_df,
        prophet_effects_by_kecamatan=prophet_effects,
        start_date=target,
        horizon_days=1,
    )
    points = attach_confidence_intervals(points, metrics.get("cv_fold_scores", []))

    kec_lookup = {k.id: k for k in db.execute(select(Kecamatan)).scalars().all()}
    if not kec_lookup:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Kecamatan reference table is empty — run scripts/seed_db.py first.",
        )

    cells: list[HeatmapCellOut] = []
    for p in points:
        kec = kec_lookup.get(p.kecamatan_id)
        if kec is None:
            continue
        cells.append(
            HeatmapCellOut(
                kecamatan_id=p.kecamatan_id,
                kecamatan_name=kec.name,
                municipality_id=kec.municipality_id,
                latitude=kec.latitude,
                longitude=kec.longitude,
                predicted_volume_tonnes=p.predicted_volume_tonnes,
                risk_level=p.risk_level,
                demand_multiplier=p.demand_multiplier,
            )
        )

    # Deterministic ordering for stable frontend rendering/diffing across polls.
    cells.sort(key=lambda c: c.kecamatan_id)

    return HeatmapResponse(forecast_date=target, cells=cells)
