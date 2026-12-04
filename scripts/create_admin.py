"""Idempotent production admin bootstrap script.

Reads ADMIN_USERNAME, ADMIN_EMAIL, and ADMIN_PASSWORD from environment variables
(never printing any secret values) and creates the default company and first admin
user only when the users table is empty.
"""

import os
import sys

from app.core.security import get_password_hash
from app.db.session import SessionLocal
from app.models.company import Company
from app.models.user import User


def create_initial_admin() -> int:
    db = SessionLocal()
    try:
        if db.query(User).count() > 0:
            print("Users already exist; skipping admin bootstrap.")
            return 0

        username = (os.getenv("ADMIN_USERNAME") or "").strip()
        email = (os.getenv("ADMIN_EMAIL") or "").strip() or None
        password = os.getenv("ADMIN_PASSWORD") or ""

        if not username or len(password) < 6:
            print(
                "ADMIN_USERNAME and ADMIN_PASSWORD (min 6 chars) must be set when no users exist.",
                file=sys.stderr,
            )
            return 1

        company = db.query(Company).first()
        if company is None:
            company = Company(name="Default Company", industry="Supply Chain")
            db.add(company)
            db.commit()
            db.refresh(company)

        admin = User(
            username=username,
            email=email,
            hashed_password=get_password_hash(password),
            role="admin",
            company_id=company.id,
            is_active=True,
        )
        db.add(admin)
        db.commit()
        print(f"Created initial admin user '{username}' (company_id={company.id}).")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(create_initial_admin())
