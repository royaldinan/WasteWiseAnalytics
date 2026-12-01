"""
Events endpoint — proposal section 2.1 output (3): "event overlay
highlighting upcoming high-risk dates" and the Simulator's crowd-permit
input source (section 2.1: "input crowd magnitude — including formal
crowd permit data where available").

This is deliberately separate from app.ml.inference.get_active_events,
which only reads the static KNOWN_NATIONAL_EVENTS_2026 seed constant for
feature-building at prediction time and never touches this table. This
router is the DB-backed source of truth for the *operational* calendar
that DLH planners view and maintain day to day:

  - National/recurring events (Idul Fitri, Car Free Day, ...) are loaded
    once via ingestion.seed_reference_calendar() with risk_source =
    public_calendar.
  - Planners/admins can additionally register ad-hoc crowd events (GBK
    concerts, marathons, fairs) with either verified_permit (formal DLH
    crowd permit on file) or organiser_estimate (unverified) as the
    risk_source — surfaced distinctly in the frontend event overlay so
    planners can see how much to trust each footfall figure.

GET    /api/v1/events              — list, filterable by date range/type
GET    /api/v1/events/upcoming      — next N days, high-risk-first ordering
POST   /api/v1/events               — planner/admin: register a new event
DELETE /api/v1/events/{event_id}    — planner/admin: remove a mis-entered event
"""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import EventCalendarEntry, EventRiskSource, User, UserRole
from app.db.session import get_db
from app.core.security import get_current_user, require_role
from app.schemas import EventCreate, EventOut

router = APIRouter(prefix="/events", tags=["events"])


def _to_event_out(row: EventCalendarEntry) -> EventOut:
    return EventOut(
        id=str(row.id),
        event_date=row.event_date,
        event_type=row.event_type,
        name=row.name,
        location=row.location,
        estimated_footfall=row.estimated_footfall,
        risk_source=row.risk_source.value if hasattr(row.risk_source, "value") else row.risk_source,
    )


@router.get("", response_model=list[EventOut])
def list_events(
    start_date: date | None = Query(default=None, description="Defaults to today"),
    end_date: date | None = Query(default=None, description="Defaults to +90 days"),
    event_type: str | None = Query(default=None),
    kecamatan_id: str | None = Query(default=None, description="Filter to events affecting this kecamatan"),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[EventOut]:
    start = start_date or date.today()
    end = end_date or (start + timedelta(days=90))
    if end < start:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="end_date must be on or after start_date")

    stmt = select(EventCalendarEntry).where(
        EventCalendarEntry.event_date >= start, EventCalendarEntry.event_date <= end
    )
    if event_type:
        stmt = stmt.where(EventCalendarEntry.event_type == event_type)
    if kecamatan_id:
        stmt = stmt.where(EventCalendarEntry.affected_kecamatan_id == kecamatan_id)
    stmt = stmt.order_by(EventCalendarEntry.event_date.asc())

    rows = db.execute(stmt).scalars().all()
    return [_to_event_out(r) for r in rows]


@router.get("/upcoming", response_model=list[EventOut])
def upcoming_events(
    days_ahead: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[EventOut]:
    """
    Feeds the dashboard's event-overlay strip: what's coming up, ordered so
    the largest estimated_footfall (i.e. the most disruptive) surfaces
    first within each date — nulls (undetermined footfall) sort last.
    """
    today = date.today()
    horizon = today + timedelta(days=days_ahead)
    stmt = (
        select(EventCalendarEntry)
        .where(EventCalendarEntry.event_date >= today, EventCalendarEntry.event_date <= horizon)
        .order_by(
            EventCalendarEntry.event_date.asc(),
            EventCalendarEntry.estimated_footfall.desc().nulls_last(),
        )
    )
    rows = db.execute(stmt).scalars().all()
    return [_to_event_out(r) for r in rows]


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(
    body: EventCreate,
    db: Session = Depends(get_db),
    _planner: User = Depends(require_role(UserRole.admin, UserRole.planner)),
) -> EventOut:
    """
    Planner or admin. require_role() checks explicit set membership (see
    security.py) — both roles must be listed here, since admin is not
    implicitly a superset of planner in that check.

    Takes an EventCreate JSON body (not scalar params) so the payload
    doesn't need URL-encoding on the frontend and event names/locations
    with special characters don't need manual escaping.
    """
    try:
        risk_source = EventRiskSource(body.risk_source)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid risk_source '{body.risk_source}'. Valid: {[r.value for r in EventRiskSource]}",
        )

    row = EventCalendarEntry(
        event_date=body.event_date,
        event_type=body.event_type,
        name=body.name,
        location=body.location,
        affected_kecamatan_id=body.affected_kecamatan_id,
        estimated_footfall=body.estimated_footfall,
        risk_source=risk_source,
        source="manual_entry",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _to_event_out(row)


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
def delete_event(
    event_id: str,
    db: Session = Depends(get_db),
    _planner: User = Depends(require_role(UserRole.admin, UserRole.planner)),
) -> None:
    row = db.get(EventCalendarEntry, event_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    db.delete(row)
    db.commit()
    return None
