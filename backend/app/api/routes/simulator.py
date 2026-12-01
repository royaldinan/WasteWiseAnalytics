"""
Simulator endpoint — proposal section 2.1: "A dedicated Simulator module
allows planners to input crowd magnitude — including formal crowd permit
data where available — and receive real-time estimates of waste volumes,
TPS/TPA facility needs, and fleet armada requirements."

Calculation basis (all constants from config.py, matching proposal 5.4/2.1):
  - event waste = crowd_size × EVENT_WASTE_KG_PER_PERSON (0.35 kg/person),
    scaled by duration_hours relative to a 6-hour reference event length
    (a half-day festival/concert baseline) so a 2-hour Car Free Day and a
    18-hour Idul Fitri exodus don't get identical per-person waste
  - baseline impact = the affected scope's (citywide or one kecamatan)
    already-forecast volume for that day, so the response shows total
    burden, not just the event's marginal contribution
  - worker-hours / trucks = same WORKER_HOUR_RATE_TONNES /
    TRUCK_CAPACITY_TONNES arithmetic as /manhour, applied to the
    *additional* tonnes only (temporary surge staffing, not baseline crew)
  - TPS facilities = additional tonnes / TPS_CAPACITY_TONNES_PER_DAY,
    ceiling'd, since a fractional facility isn't deployable

This endpoint is intentionally synchronous and fast (no model inference) —
proposal calls out "real-time estimates ... as users adjust crowd
parameters", so it uses baseline_tonnes / the day's own /forecast-derived
citywide baseline rather than re-running XGBoost per keystroke.
"""
import math
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.limiter import limiter
from app.core.security import get_current_user
from app.db.models import EventRiskSource, Kecamatan, SimulatorLog, User, WasteRecord
from app.db.session import get_db
from app.ml.data.seed_data import EVENT_TYPE_CONFIG
from app.ml.features.build_features import KECAMATAN_BASELINE
from app.ml.inference import classify_risk
from app.schemas import SimulatorRequest, SimulatorResponse

router = APIRouter(prefix="/simulator", tags=["simulator"])
settings = get_settings()

REFERENCE_EVENT_DURATION_HOURS = 6.0


def _baseline_for_scope(db: Session, location_scope: str, target: date) -> float:
    """
    Citywide: sum of every kecamatan's most recent known volume near
    `target` (falls back to structural baseline_tonnes if no records yet).
    Single kecamatan: that district's own recent volume / baseline.
    """
    if location_scope != "citywide":
        recent = db.execute(
            select(WasteRecord.volume_tonnes)
            .where(WasteRecord.kecamatan_id == location_scope, WasteRecord.record_date < target)
            .order_by(WasteRecord.record_date.desc())
            .limit(1)
        ).scalar_one_or_none()
        if recent is not None:
            return float(recent)
        return KECAMATAN_BASELINE.get(location_scope, 0.0)

    lookback_start = target - timedelta(days=7)
    rows = db.execute(
        select(WasteRecord.kecamatan_id, WasteRecord.volume_tonnes)
        .where(WasteRecord.record_date >= lookback_start, WasteRecord.record_date < target)
        .order_by(WasteRecord.record_date.asc())
    ).all()
    if rows:
        latest_by_kec: dict[str, float] = {}
        for kec_id, vol in rows:
            latest_by_kec[kec_id] = float(vol)  # rows now genuinely ordered by date asc; last write wins per kec
        return sum(latest_by_kec.values())
    return sum(KECAMATAN_BASELINE.values())


@router.post("", response_model=SimulatorResponse)
@limiter.limit(settings.RATE_LIMIT_SIMULATOR)
def run_simulation(
    request: Request,
    body: SimulatorRequest,
    target_date: date = Query(default=None, description="Day the scenario applies to; defaults to tomorrow"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SimulatorResponse:
    target = target_date or (date.today() + timedelta(days=1))

    cfg = EVENT_TYPE_CONFIG.get(body.event_type)
    if cfg is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown event_type '{body.event_type}'. Valid: {sorted(EVENT_TYPE_CONFIG.keys())}",
        )

    if body.location_scope != "citywide":
        kec = db.get(Kecamatan, body.location_scope)
        if kec is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Unknown location_scope '{body.location_scope}' (must be a kecamatan id or 'citywide')",
            )

    try:
        risk_source = EventRiskSource(body.risk_source)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid risk_source '{body.risk_source}'. Valid: {[r.value for r in EventRiskSource]}",
        )

    duration_scale = body.duration_hours / REFERENCE_EVENT_DURATION_HOURS
    event_waste_kg = body.crowd_size * settings.EVENT_WASTE_KG_PER_PERSON * duration_scale
    event_waste_tonnes = round(event_waste_kg / 1000.0, 2)

    baseline_impact = round(_baseline_for_scope(db, body.location_scope, target), 2)
    total_day_volume = round(baseline_impact + event_waste_tonnes, 2)

    demand_multiplier = (total_day_volume / baseline_impact) if baseline_impact > 0 else 1.0
    risk_level = classify_risk(demand_multiplier)

    worker_hours = round(event_waste_tonnes / settings.WORKER_HOUR_RATE_TONNES, 1)
    temp_workers = math.ceil(worker_hours / body.duration_hours) if body.duration_hours > 0 else 0

    daily_capacity_per_truck = settings.TRUCK_CAPACITY_TONNES * settings.TRUCK_TRIPS_PER_DAY
    trucks_required = math.ceil(event_waste_tonnes / daily_capacity_per_truck) if daily_capacity_per_truck > 0 else 0
    # Standby fleet: higher-risk events (crowd unpredictability, egress timing) get a
    # precautionary margin; matches the same critical/high/medium/normal bands used everywhere.
    standby_ratio = {"critical": 0.5, "high": 0.35, "medium": 0.2, "normal": 0.1}[risk_level]
    standby_trucks = math.ceil(trucks_required * standby_ratio)

    tps_required = math.ceil(event_waste_tonnes / settings.TPS_CAPACITY_TONNES_PER_DAY) if settings.TPS_CAPACITY_TONNES_PER_DAY > 0 else 0
    # Overflow trucks: additional hauls needed if nearest TPS is already near capacity —
    # conservative fixed allowance scaled by risk tier rather than live TPS occupancy
    # (proposal's data sources don't include live TPS fill-level telemetry, unlike e.g.
    # Sensoneo's IoT approach explicitly contrasted in section 4.2).
    overflow_trucks = math.ceil(trucks_required * (0.25 if risk_level in ("critical", "high") else 0.0))

    basis = (
        f"{body.crowd_size:,} people × {settings.EVENT_WASTE_KG_PER_PERSON} kg/person "
        f"× {duration_scale:.2f}x duration factor ({body.duration_hours}h vs {REFERENCE_EVENT_DURATION_HOURS:.0f}h reference) "
        f"= {event_waste_tonnes}t additional waste. Baseline for scope '{body.location_scope}' on {target.isoformat()}: "
        f"{baseline_impact}t. Risk source: {risk_source.value}."
    )

    response = SimulatorResponse(
        event_label=cfg.get("label", body.event_type),
        event_waste_tonnes=event_waste_tonnes,
        baseline_impact_tonnes=baseline_impact,
        total_additional_tonnes=event_waste_tonnes,
        total_day_volume_tonnes=total_day_volume,
        risk_level=risk_level,
        worker_hours_required=worker_hours,
        temporary_workers_recommended=temp_workers,
        trucks_required=trucks_required,
        standby_trucks_recommended=standby_trucks,
        tps_facilities_required=tps_required,
        overflow_trucks_recommended=overflow_trucks,
        calculation_basis=basis,
        logged_at=datetime.now(timezone.utc),
    )

    log = SimulatorLog(
        user_id=user.id,
        event_type=body.event_type,
        crowd_size=body.crowd_size,
        duration_hours=body.duration_hours,
        location_scope=body.location_scope,
        risk_source=risk_source,
        result_payload=response.model_dump(mode="json"),
    )
    db.add(log)
    db.commit()

    return response
