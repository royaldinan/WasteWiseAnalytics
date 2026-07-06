#!/usr/bin/env python3
"""
scripts/seed_db.py — first-run setup: create tables, seed kecamatan/
municipality reference data, and load the national event calendar.

Run once before the first `scripts/run_training.py` (or before the first
retrain in a fresh environment/Docker deployment). Safe to re-run — every
step is idempotent (checks before inserting), matching the guard pattern
already established by ensure_kecamatan_seeded() in app/ml/data/ingestion.py.

Usage:
    python scripts/seed_db.py
    python scripts/seed_db.py --drop-first    # dev/testing only: drops all tables first
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Allow running as `python scripts/seed_db.py` from the project root without
# needing the package pre-installed — mirrors how run_training.py is invoked.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.session import Base, SessionLocal, engine  # noqa: E402
from app.ml.training.pipeline import ensure_reference_data_seeded  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("wastewise.scripts.seed_db")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create tables and seed WasteWise Analytics reference data.")
    parser.add_argument(
        "--drop-first",
        action="store_true",
        help="DROP all tables before creating them. Destroys existing data — dev/testing only, never production.",
    )
    args = parser.parse_args()

    if args.drop_first:
        confirm = input(
            "This will DROP ALL TABLES and destroy existing data. Type 'yes' to confirm: "
        )
        if confirm.strip().lower() != "yes":
            logger.info("Aborted — no changes made.")
            return
        logger.warning("Dropping all tables...")
        Base.metadata.drop_all(bind=engine)

    logger.info("Creating tables (if not already present)...")
    Base.metadata.create_all(bind=engine)
    logger.info("Tables ready.")

    db = SessionLocal()
    try:
        ensure_reference_data_seeded(db)
    finally:
        db.close()

    logger.info(
        "Seed complete. Next step: `python scripts/run_training.py` to ingest historical "
        "data and train the first model."
    )


if __name__ == "__main__":
    main()
