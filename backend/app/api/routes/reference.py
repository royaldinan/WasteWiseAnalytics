"""
Reference/lookup data — kecamatan and municipality lists, plus the fixed
event-type catalogue. Not a proposal-numbered output on its own, but every
other panel depends on it: the Leaflet.js heatmap needs kecamatan
lat/lon+color for pins (section 5.1), the events form needs
affected_kecamatan_id options, the simulator needs location_scope options,
and man-hour needs municipality_id for its filter dropdown.

Kept intentionally read-only and lightweight (no auth-gated writes here —
kecamatan/municipality boundaries are fixed at seed time via
scripts/seed_db.py, not edited through the API).

GET /api/v1/reference/kecamatan
GET /api/v1/reference/municipalities
GET /api/v1/reference/event-types
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.models import Kecamatan, Municipality, User
from app.db.session import get_db
from app.ml.data.seed_data import EVENT_TYPE_CONFIG
from app.schemas import KecamatanOut, MunicipalityOut

router = APIRouter(prefix="/reference", tags=["reference"])


@router.get("/kecamatan", response_model=list[KecamatanOut])
def list_kecamatan(
    municipality_id: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[KecamatanOut]:
    stmt = select(Kecamatan)
    if municipality_id:
        stmt = stmt.where(Kecamatan.municipality_id == municipality_id)
    stmt = stmt.order_by(Kecamatan.name.asc())
    rows = db.execute(stmt).scalars().all()
    return [
        KecamatanOut(
            id=k.id,
            name=k.name,
            municipality_id=k.municipality_id,
            latitude=k.latitude,
            longitude=k.longitude,
            baseline_tonnes=k.baseline_tonnes,
        )
        for k in rows
    ]


@router.get("/municipalities", response_model=list[MunicipalityOut])
def list_municipalities(
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[MunicipalityOut]:
    rows = db.execute(select(Municipality).order_by(Municipality.name.asc())).scalars().all()
    return [MunicipalityOut(id=m.id, name=m.name, color_hex=m.color_hex) for m in rows]


@router.get("/event-types")
def list_event_types(_user: User = Depends(get_current_user)) -> dict:
    """
    Raw EVENT_TYPE_CONFIG passthrough (multiplier/label per type) — the
    simulator form and events form both need this to populate their
    event_type select and show the expected demand multiplier before
    submission. Not wrapped in a Pydantic schema since it's a fixed
    internal config dict, not a DB-backed resource.
    """
    return EVENT_TYPE_CONFIG
