"""Generate and persist 7-day and 30-day cash flow forecasts for the seed company."""

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.db.session import SessionLocal
from app.models.company import Company
from app.services.forecast_service import generate_cash_forecast, save_forecast


def main() -> None:
    db = SessionLocal()
    try:
        company = db.query(Company).first()
        if not company:
            raise RuntimeError("No company found in database.")

        result = generate_cash_forecast(db=db, company_id=company.id)
        rows = save_forecast(db=db, company_id=company.id, result=result)
        print(
            f"Company {company.id} ({company.name}) | as_of={result['as_of']} | "
            f"status={result['status']} | model_used={result['model_used']}"
        )
        print(
            f"  net_7d=₹{result['net_7d']:,.2f} | net_30d=₹{result['net_30d']:,.2f} | "
            f"min_balance_30d=₹{result['min_balance_30d']:,.2f}"
        )
        for r in rows:
            print(
                f"  Saved Forecast id={r.id}: horizon={r.horizon_days}d, "
                f"inflow=₹{r.expected_inflow:,.2f}, outflow=₹{r.expected_outflow:,.2f}, "
                f"net=₹{r.net_liquidity:,.2f}, gap=₹{r.liquidity_gap:,.2f}, status={r.status}"
            )
    finally:
        db.close()


if __name__ == "__main__":
    main()
