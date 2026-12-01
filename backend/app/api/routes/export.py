"""
Excel (.xlsx) export — proposal section 2.1 output (5): "export for
integration into existing DLH scheduling workflows." Reuses the exact same
forecast engine as /forecast (app/ml/inference.generate_forecast), flattened
to one row per kecamatan per forecast day, since that's the shape a planner
pastes into an existing spreadsheet — not the nested day->kecamatan JSON
the dashboard itself consumes.

Originally shipped as CSV; switched to .xlsx so the output opens directly
in Excel with proper column typing (numeric columns stay numeric instead of
importing as text) and matches the .xls/.xlsx format DLH's own DIKPLHD/
SIPSN source files use. Uses pandas.DataFrame.to_excel() with the openpyxl
engine (see requirements.txt) rather than a hand-rolled CSV writer.

GET /api/v1/export/forecast.xlsx?horizon_days=30&start_date=2026-07-10
"""
from __future__ import annotations

import io
from datetime import date, timedelta

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_current_user
from app.db.models import Kecamatan, User, WasteRecord
from app.db.session import get_db
from app.ml.inference import attach_confidence_intervals, generate_forecast
from app.ml.registry import NoActiveModelError, get_active_forecast_run, get_active_model

router = APIRouter(prefix="/export", tags=["export"])
settings = get_settings()

_EXPORT_COLUMNS = [
    "forecast_date",
    "day_of_week",
    "kecamatan_id",
    "kecamatan_name",
    "municipality_id",
    "predicted_volume_tonnes",
    "ci_lower_tonnes",
    "ci_upper_tonnes",
    "risk_level",
    "demand_multiplier",
]
_WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


@router.get("/forecast.xlsx")
def export_forecast_xlsx(
    horizon_days: int = Query(
        default=30, ge=settings.FORECAST_MIN_HORIZON_DAYS, le=settings.FORECAST_MAX_HORIZON_DAYS
    ),
    start_date: date | None = Query(default=None, description="Defaults to tomorrow"),
    municipality_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> StreamingResponse:
    start = start_date or (date.today() + timedelta(days=1))

    try:
        model, metrics, prophet_effects = get_active_model(db)
    except NoActiveModelError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    active_run = get_active_forecast_run(db)
    model_version = active_run.model_version if active_run is not None else "unknown"

    lookback_start = start - timedelta(days=60)
    waste_rows = db.execute(
        select(WasteRecord.kecamatan_id, WasteRecord.record_date, WasteRecord.volume_tonnes).where(
            WasteRecord.record_date >= lookback_start, WasteRecord.record_date < start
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
        start_date=start,
        horizon_days=horizon_days,
    )
    points = attach_confidence_intervals(points, metrics.get("cv_fold_scores", []))

    kec_stmt = select(Kecamatan)
    if municipality_id:
        kec_stmt = kec_stmt.where(Kecamatan.municipality_id == municipality_id)
    kec_lookup = {k.id: k for k in db.execute(kec_stmt).scalars().all()}
    if not kec_lookup:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Kecamatan reference table is empty — run scripts/seed_db.py first.",
        )

    rows: list[dict] = []
    for p in sorted(points, key=lambda p: (p.forecast_date, p.kecamatan_id)):
        kec = kec_lookup.get(p.kecamatan_id)
        if kec is None:
            continue
        rows.append(
            {
                # Kept as a native date (not .isoformat() string) so Excel
                # imports this column as a real date cell — sortable/
                # filterable natively — instead of left-aligned text.
                "forecast_date": p.forecast_date,
                "day_of_week": _WEEKDAY_NAMES[p.forecast_date.weekday()],
                "kecamatan_id": p.kecamatan_id,
                "kecamatan_name": kec.name,
                "municipality_id": kec.municipality_id,
                "predicted_volume_tonnes": round(p.predicted_volume_tonnes, 3),
                "ci_lower_tonnes": round(p.ci_lower_tonnes, 3),
                "ci_upper_tonnes": round(p.ci_upper_tonnes, 3),
                "risk_level": p.risk_level,
                "demand_multiplier": p.demand_multiplier,
            }
        )

    row_count = len(rows)
    export_df = pd.DataFrame(rows, columns=_EXPORT_COLUMNS)

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        export_df.to_excel(writer, sheet_name="Forecast", index=False)
        # Widen columns roughly to fit their header/content so the file
        # doesn't open with every column clipped to Excel's default width.
        worksheet = writer.sheets["Forecast"]
        for col_idx, col_name in enumerate(_EXPORT_COLUMNS, start=1):
            max_len = max(len(col_name), export_df[col_name].astype(str).map(len).max() if row_count else 0)
            worksheet.column_dimensions[get_column_letter(col_idx)].width = max_len + 2

    buffer.seek(0)
    filename = f"wastewise_forecast_{start.isoformat()}_{horizon_days}d.xlsx"
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Model-Version": model_version,
        "X-Row-Count": str(row_count),
    }
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )
