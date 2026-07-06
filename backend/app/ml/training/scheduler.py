"""
Monthly retrain scheduler — proposal section 5.5: "Automated retraining
pipelines refresh model weights monthly as new MSW data becomes available,
ensuring forecast accuracy does not degrade over time."

Uses APScheduler's BackgroundScheduler (in-process, no separate worker
infrastructure needed — appropriate for this prototype's single-instance
deployment target per proposal 5.1: "Docker containers portable across
AWS, Google Cloud, or on-premises government server infrastructure").

Fires on RETRAIN_CRON_DAY_OF_MONTH (config.py, default: 1st of each month)
at 02:00 local time — deliberately off-hours so a multi-minute training
run never competes with DLH planners' daytime dashboard usage.

Started from main.py's lifespan context manager on app startup, stopped
cleanly on shutdown. Shares app.ml.training.pipeline.train_and_activate
with the manual script and the admin retrain endpoint — see that module's
docstring for why a single shared implementation matters here.
"""
from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.ml.training.pipeline import RetrainError, train_and_activate

logger = logging.getLogger("wastewise.scheduler")
settings = get_settings()

_scheduler: BackgroundScheduler | None = None


def _scheduled_retrain_job() -> None:
    logger.info("Monthly scheduled retrain starting (day_of_month=%d)...", settings.RETRAIN_CRON_DAY_OF_MONTH)
    db = SessionLocal()
    try:
        result = train_and_activate(db)
        logger.info(
            "Monthly scheduled retrain succeeded: model_version=%s rmse=%.4f",
            result.model_version, result.rmse,
        )
    except RetrainError as exc:
        # Deliberately does not raise — an uncaught exception here would
        # kill the APScheduler job thread silently. Logging at ERROR is
        # the visible failure mode; GET /api/v1/health's
        # active_model_version simply won't advance, which is itself a
        # signal an operator can alert on.
        logger.error("Monthly scheduled retrain failed: %s", exc)
    except Exception:  # noqa: BLE001 — outermost boundary for a background job thread
        logger.exception("Monthly scheduled retrain hit an unexpected error")
    finally:
        db.close()


def start_scheduler() -> BackgroundScheduler:
    """Called once from main.py's startup lifespan. Idempotent — returns the existing instance if already running."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return _scheduler

    _scheduler = BackgroundScheduler(timezone="Asia/Jakarta")
    _scheduler.add_job(
        _scheduled_retrain_job,
        trigger=CronTrigger(day=settings.RETRAIN_CRON_DAY_OF_MONTH, hour=2, minute=0),
        id="monthly_retrain",
        name="WasteWise monthly model retrain",
        replace_existing=True,
        misfire_grace_time=3600,  # if the process was down at 02:00, still run within an hour of restart
    )
    _scheduler.start()
    logger.info(
        "Retrain scheduler started: monthly on day %d at 02:00 Asia/Jakarta.",
        settings.RETRAIN_CRON_DAY_OF_MONTH,
    )
    return _scheduler


def stop_scheduler() -> None:
    """Called from main.py's shutdown lifespan."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("Retrain scheduler stopped.")
    _scheduler = None
