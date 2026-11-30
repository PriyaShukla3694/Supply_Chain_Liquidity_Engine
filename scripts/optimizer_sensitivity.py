"""Sensitivity analysis for delay_cost_factor on seed data as-of 2015-04-15."""

from collections import Counter
from datetime import date
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.company import Company
from app.services import discount_optimizer


def main() -> None:
    settings.REFERENCE_DATE = date(2015, 4, 15)
    db = SessionLocal()
    try:
        company = db.query(Company).first()
        if not company:
            raise RuntimeError("No company found in database.")

        orig_get_rule = discount_optimizer.get_business_rule
        print("delay_cost_factor | recs | total_discount_inr | total_ebv_inr | rates (0.5/1.0/1.5) | tiers (A/B/C)")
        print("-" * 96)

        for dcf in (0.01, 0.03, 0.05):
            def patched_rule(db_sess, key, _dcf=dcf):
                if key == "optimizer":
                    return {"delay_cost_factor": _dcf, "p_accept_scale": 0.01}
                return orig_get_rule(db_sess, key)

            discount_optimizer.get_business_rule = patched_rule
            res = discount_optimizer.generate_discount_recommendations(db, company.id)
            recs = res["recommendations"]
            total_disc = sum(r["discount_amount"] for r in recs)
            total_ebv = sum(r["ebv"] or 0 for r in recs)
            rates = Counter(str(r["offered_rate_pct"]) for r in recs)
            tiers = Counter((r["buyer_tier"] or "").strip().upper() for r in recs)
            print(
                f"{dcf:.2f} | {len(recs)} | {total_disc:.2f} | {total_ebv:.2f} | "
                f"{rates.get('0.005', 0)}/{rates.get('0.010', 0)}/{rates.get('0.015', 0)} | "
                f"{tiers.get('A', 0)}/{tiers.get('B', 0)}/{tiers.get('C', 0)}"
            )
    finally:
        db.rollback()
        db.close()


if __name__ == "__main__":
    main()
