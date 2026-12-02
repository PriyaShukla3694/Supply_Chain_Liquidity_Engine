"""Cleanup API-created test DiscountOffer rows from manual testing.

Dry-run by default; pass --apply to delete matching rows.
Never touches seed rows (e.g. data_origin='SIMULATED_DEMONSTRATION_OFFER_HISTORY')
and never deletes audit_logs.
"""

import argparse
import os
import sys

from sqlalchemy import or_

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SessionLocal
from app.models.audit_log import AuditLog
from app.models.discount_offer import DiscountOffer


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean up API-created test discount offers.")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute deletion of API-created discount_offers rows (default: dry-run).",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        candidates = (
            db.query(DiscountOffer)
            .filter(
                or_(DiscountOffer.data_origin.is_(None), DiscountOffer.data_origin == "api"),
                DiscountOffer.offer_id.like("OFF-%-%"),
            )
            .order_by(DiscountOffer.created_at.desc())
            .all()
        )

        if not candidates:
            print("No API-created DiscountOffer rows found.")
            return

        offer_ids = [o.offer_id for o in candidates]
        audits = (
            db.query(AuditLog)
            .filter(
                AuditLog.entity_type == "discount_offer",
                AuditLog.entity_id.in_(offer_ids),
            )
            .order_by(AuditLog.id.asc())
            .all()
        )
        creator_by_offer: dict[str, int | None] = {}
        for a in audits:
            if a.entity_id not in creator_by_offer:
                creator_by_offer[a.entity_id] = a.user_id

        print(
            f"{'offer_id':<24} {'invoice_id':<12} {'status':<12} "
            f"{'offer_date':<12} {'data_origin':<14} {'created_by'}"
        )
        print("-" * 88)
        for o in candidates:
            origin = o.data_origin or "<NULL>"
            created_by = creator_by_offer.get(o.offer_id, o.approved_by)
            print(
                f"{o.offer_id:<24} {o.invoice_id:<12} {o.status:<12} "
                f"{str(o.offer_date):<12} {origin:<14} {created_by if created_by is not None else '-'}"
            )

        if not args.apply:
            print(
                f"\nDRY RUN: would delete {len(candidates)} API-created discount_offers row(s); "
                "seed rows and audit_logs are never touched. Re-run with --apply to execute."
            )
            return

        deleted = (
            db.query(DiscountOffer)
            .filter(DiscountOffer.offer_id.in_(offer_ids))
            .delete(synchronize_session=False)
        )
        db.commit()
        print(
            f"\nAPPLIED: deleted {deleted} API-created discount_offers row(s); "
            "seed rows and audit_logs untouched."
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
