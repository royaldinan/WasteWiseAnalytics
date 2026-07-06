"""
Retrain trigger — admin-only manual retrain, complementing the monthly
APScheduler job (app/ml/training/scheduler.py, proposal section 5.5:
"Automated retraining pipelines refresh model weights monthly"). Exists so
an admin can force a retrain immediately after a manual data correction,
a live-source cutover, or ahead of a scheduled cycle, without waiting for
the 1st-of-month job.

Runs synchronously in a FastAPI BackgroundTask rather than blocking the
request — training (ingestion + feature build + Prophet + XGBoost + CV)
can take tens of seconds to minutes depending on data volume, and the
admin doesn't need to hold a connection open for that. Progress/result is
visible afterward via GET /api/v1/health (active_model_version bumps once
the new run is marked active) or GET /api/v1/retrain/status.

POST /api/v1/retrain
GET  /api/v1/retrain/status
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from threading import Lock

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import require_role
from app.db.models import User, UserRole
from app.db.session import SessionLocal, get_db
from app.ml.training.pipeline import RetrainError, train_and_activate

router = APIRouter(prefix="/retrain", tags=["retrain"])
logger = logging.getLogger("wastewise.retrain")

# Process-local status tracker. A single-instance deployment (this
# prototype's target — see proposal 5.5 "on-premises government server")
# doesn't need a distributed lock; multi-instance production deployment
# would move this to a DB row or Redis key instead.
_state_lock = Lock()
_retrain_state: dict = {
    "status": "idle",  # idle | running | success | failed
    "started_at": None,
    "finished_at": None,
    "model_version": None,
    "error": None,
}


def _run_retrain_job() -> None:
    with _state_lock:
        _retrain_state.update(status="running", started_at=datetime.now(timezone.utc), finished_at=None, error=None)

    db = SessionLocal()
    try:
        result = train_and_activate(db)
        with _state_lock:
            _retrain_state.update(
                status="success",
                finished_at=datetime.now(timezone.utc),
                model_version=result.model_version,
                error=None,
            )
        logger.info("Manual retrain succeeded: model_version=%s rmse=%.4f", result.model_version, result.rmse)
    except RetrainError as exc:
        with _state_lock:
            _retrain_state.update(status="failed", finished_at=datetime.now(timezone.utc), error=str(exc))
        logger.error("Manual retrain failed: %s", exc)
    except Exception as exc:  # noqa: BLE001 — surface unexpected errors in status rather than losing them
        with _state_lock:
            _retrain_state.update(status="failed", finished_at=datetime.now(timezone.utc), error=f"Unexpected: {exc}")
        logger.exception("Manual retrain hit an unexpected error")
    finally:
        db.close()


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def trigger_retrain(
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role(UserRole.admin)),
) -> dict:
    with _state_lock:
        if _retrain_state["status"] == "running":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A retrain is already running. Check GET /api/v1/retrain/status.",
            )
    background_tasks.add_task(_run_retrain_job)
    return {"detail": "Retrain started in background.", "status_endpoint": "/api/v1/retrain/status"}


@router.get("/status")
def get_retrain_status(_admin: User = Depends(require_role(UserRole.admin))) -> dict:
    with _state_lock:
        return dict(_retrain_state)
