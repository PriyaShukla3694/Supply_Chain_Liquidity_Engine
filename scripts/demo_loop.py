"""Demo loop: forecast -> discount optimizer for seed company (default vs simulated URGENT override)."""

from datetime import date
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.core.business_rules import get_business_rule, set_business_rule
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.company import Company
from app.services.discount_optimizer import generate_discount_recommendations
from app.services.forecast_service import generate_cash_forecast


def _print_run(label: str, fc: dict, opt: dict) -> None:
    print(f"\n=== {label} ===")
    print(
        f"Forecast: status={fc['status']}, net_7d=₹{fc['net_7d']:,.2f}, net_30d=₹{fc['net_30d']:,.2f} | "
        f"Optimizer: urgency_source={opt['urgency_source']}, override_active={opt['override_active']}"
    )
    print(
        f"Eligible invoice value: ₹{opt['eligible_invoice_value']:,.2f} | "
        f"Weekly budget: ₹{opt['weekly_budget']:,.2f} | Used (new recs): ₹{opt['new_recommendation_total']:,.2f} | "
        f"Recs count: {len(opt['recommendations'])}"
    )
    print(f"{'invoice':>10} | {'tier':<4} | {'P(late)':>7} | {'rate':>6} | {'discount_inr':>12} | {'ebv_inr':>10}")
    print("-" * 64)
    for r in opt["recommendations"]:
        print(
            f"{r['invoice_id']:>10} | {r['buyer_tier']:<4} | {r['p_late']:>7.3f} | "
            f"{float(r['offered_rate_pct'])*100:>5.1f}% | {r['discount_amount']:>12,.2f} | {r['ebv']:>10,.2f}"
        )


def main() -> None:
    settings.REFERENCE_DATE = date(2015, 4, 15)
    db = SessionLocal()
    try:
        company = db.query(Company).first()
        if not company:
            raise RuntimeError("No company found in database.")

        orig_override = get_business_rule(db, "forecast.urgency_override")

        # (a) Default (HEALTHY)
        set_business_rule(db, "forecast.urgency_override", None, updated_by="demo_loop")
        fc_default = generate_cash_forecast(db, company.id, as_of=date(2015, 4, 15))
        opt_default = generate_discount_recommendations(db, company.id)
        _print_run("(a) DEFAULT (HEALTHY)", fc_default, opt_default)

        # (b) Simulated manual override = URGENT (not a forecast result)
        set_business_rule(db, "forecast.urgency_override", "URGENT", updated_by="demo_loop")
        opt_urgent = generate_discount_recommendations(db, company.id)
        _print_run("(b) SIMULATED OVERRIDE = URGENT (NOT A FORECAST RESULT)", fc_default, opt_urgent)

        # Restore original override
        set_business_rule(db, "forecast.urgency_override", orig_override, updated_by="demo_loop")
    finally:
        db.close()


if __name__ == "__main__":
    main()
