#!/usr/bin/env python3
"""
scripts/create_admin.py — bootstrap the first admin user.

POST /api/v1/auth/users requires an existing admin token (require_role
guard in app/core/security.py), which means the very first admin can't be
created through the API — there's no admin yet to authorize the call.
This script writes directly to the DB instead, using the same
hash_password() the login flow verifies against, so the resulting account
works exactly like one created through the API.

Run once, after scripts/seed_db.py, before logging into the frontend for
the first time. Safe to re-run against an existing email — it will report
the conflict and exit without changing anything, rather than silently
resetting the password.

Usage:
    python scripts/create_admin.py
    python scripts/create_admin.py --email admin@dlh.jakarta.go.id --full-name "DLH Admin"
"""
from __future__ import annotations

import argparse
import getpass
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.security import hash_password  # noqa: E402
from app.db.models import User, UserRole  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("wastewise.scripts.create_admin")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the first admin user for WasteWise Analytics.")
    parser.add_argument("--email", help="Admin email. Prompted if omitted.")
    parser.add_argument("--full-name", help="Admin display name. Prompted if omitted.")
    args = parser.parse_args()

    email = args.email or input("Admin email: ").strip()
    full_name = args.full_name or input("Full name: ").strip()

    if not email or "@" not in email:
        logger.error("That doesn't look like a valid email. Aborting.")
        return
    if not full_name:
        logger.error("Full name can't be empty. Aborting.")
        return

    password = getpass.getpass("Admin password (input hidden): ")
    password_confirm = getpass.getpass("Confirm password: ")
    if password != password_confirm:
        logger.error("Passwords didn't match. Aborting — no changes made.")
        return
    if len(password) < 8:
        logger.error("Password should be at least 8 characters. Aborting.")
        return

    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == email).one_or_none()
        if existing is not None:
            logger.warning(
                "A user with email '%s' already exists (role=%s). No changes made. "
                "If you meant to reset their password, that needs a separate flow — "
                "this script only creates new accounts.",
                email,
                existing.role.value,
            )
            return

        user = User(
            email=email,
            hashed_password=hash_password(password),
            full_name=full_name,
            role=UserRole.admin,
        )
        db.add(user)
        db.commit()
        logger.info("Admin user created: %s (%s)", email, full_name)
        logger.info("You can now log in at the frontend, or POST /api/v1/auth/login-json.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
