#!/usr/bin/env python3
"""
scripts/run_training.py — end-to-end training run: ingestion -> feature
build -> Prophet -> XGBoost -> save artifacts -> activate ForecastRun.

Thin CLI wrapper around app.ml.training.pipeline.train_and_activate — see
that module's docstring for the full pipeline description and for why it's
shared with the admin retrain endpoint and the monthly scheduler rather
than reimplemented here.

Usage:
    python scripts/run_training.py
    python scripts/run_training.py --start 2018-01-01 --end 2025-12-31
    python scripts/run_training.py --skip-ingestion   # retrain on already-ingested data only

Prerequisite: scripts/seed_db.py must have been run at least once (creates
tables + seeds kecamatan/municipality/event-calendar reference data).
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.session import SessionLocal  # noqa: E402
from app.ml.training.pipeline import RetrainError, train_and_activate  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("wastewise.scripts.run_training")


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid date '{value}' — expected YYYY-MM-DD") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the full WasteWise Analytics training pipeline.")
    parser.add_argument(
        "--start", type=_parse_date, default=None,
        help="Ingestion window start (YYYY-MM-DD). Defaults to 2018-01-01.",
    )
    parser.add_argument(
        "--end", type=_parse_date, default=None,
        help="Ingestion window end (YYYY-MM-DD). Defaults to yesterday.",
    )
    parser.add_argument(
        "--skip-ingestion", action="store_true",
        help="Skip the ingestion step and train on whatever data already exists in the database.",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        logger.info("Starting training pipeline (skip_ingestion=%s)...", args.skip_ingestion)
        result = train_and_activate(
            db,
            start=args.start,
            end=args.end,
            run_ingestion_step=not args.skip_ingestion,
        )
    except RetrainError as exc:
        logger.error("Training failed: %s", exc)
        return 1
    finally:
        db.close()

    print()
    print("=" * 70)
    print("TRAINING COMPLETE")
    print("=" * 70)
    print(f"  Model version:        {result.model_version}")
    print(f"  RMSE (normalised):    {result.rmse}")
    print(f"  MAE (normalised):     {result.mae}")
    print(f"  R2:                   {result.r2}")
    print(f"  Training samples:     {result.n_training_samples}")
    print(f"  ForecastRun ID:       {result.forecast_run_id}")
    print("=" * 70)
    print(
        "  NOTE: this RMSE reflects the data source configured via "
        "USE_LIVE_DATA_SOURCES (synthetic unless flipped to live — see "
        "docs/DATA_INTEGRATION.md). The proposal's 0.138 figure was "
        "obtained on real 2018-2025 SIPSN/data.jakarta.go.id records this "
        "environment does not have access to."
    )
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
