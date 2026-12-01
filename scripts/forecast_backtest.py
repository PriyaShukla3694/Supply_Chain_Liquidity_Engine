"""Back-test 30-day cash flow forecast against actual cash_flows net_cash_flow.

Note: payment_risk_v1 was trained on the historical dataset, so predictions on
these 2013-2015 dates are IN-SAMPLE.
"""

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import sys

from sqlalchemy import func

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.db.session import SessionLocal
from app.models.cash_flow import CashFlow
from app.models.company import Company
from app.models.invoice import Invoice
from app.models.payment import Payment
from app.models.supplier import Supplier
from app.services.forecast_service import generate_cash_forecast


BACKTEST_DATES_12 = [
    date(2013, 3, 31),
    date(2013, 5, 31),
    date(2013, 7, 31),
    date(2013, 9, 30),
    date(2013, 11, 30),
    date(2014, 1, 31),
    date(2014, 3, 31),
    date(2014, 6, 30),
    date(2014, 9, 30),
    date(2014, 12, 31),
    date(2015, 1, 31),
    date(2015, 2, 28),
]


def _month_end_dates_2013_2015() -> list[date]:
    dates = []
    for y in (2013, 2014, 2015):
        for m in range(1, 13):
            if y == 2015 and m > 3:
                break
            if m == 12:
                d = date(y, 12, 31)
            else:
                d = date(y, m + 1, 1) - timedelta(days=1)
            if d <= date(2015, 3, 15):
                dates.append(d)
    return dates


def _actual_flows(db, company_id: int, start: date, end: date) -> tuple[float, float, float]:
    a_in, a_out, a_net = db.query(
        func.coalesce(func.sum(CashFlow.inflow_actual), 0),
        func.coalesce(func.sum(CashFlow.outflow_actual), 0),
        func.coalesce(func.sum(CashFlow.net_cash_flow), 0),
    ).filter(
        CashFlow.company_id == company_id,
        CashFlow.date >= start,
        CashFlow.date <= end,
    ).one()
    return float(a_in), float(a_out), float(a_net)


def _actual_invoice_receipts(db, company_id: int, start: date, end: date) -> float:
    inv_sum = (
        db.query(func.coalesce(func.sum(Invoice.invoice_amount), 0))
        .join(Supplier, Invoice.supplier_id == Supplier.supplier_id)
        .filter(
            Supplier.company_id == company_id,
            Invoice.settled_date >= start,
            Invoice.settled_date <= end,
        )
        .scalar()
    )
    return float(inv_sum)


def _actual_status(act_7d: float, act_30d: float) -> str:
    if act_7d < 0:
        return "URGENT"
    if act_30d < 0:
        return "WATCH"
    return "HEALTHY"


def run_eval(db, company_id: int, dates: list[date], label: str) -> None:
    print(f"\n=== {label} ({len(dates)} dates) [NOTE: payment_risk_v1 is IN-SAMPLE] ===")
    print(
        f"{'as_of':<10} | {'p_in_7':>10} | {'a_in_7':>10} | {'p_out_7':>10} | {'a_out_7':>10} | "
        f"{'p_in_30':>10} | {'a_in_30':>10} | {'p_out_30':>10} | {'a_out_30':>10} | "
        f"{'inv_30':>10} | {'pred_st':<7} | {'act_st':<7}"
    )
    print("-" * 145)

    p7_list, a7_list, p30_list, a30_list = [], [], [], []
    pin7_list, ain7_list, pout7_list, aout7_list = [], [], [], []
    pin30_list, ain30_list, pout30_list, aout30_list = [], [], [], []
    inv30_list = []
    b_trail7, b_trail30 = [], []
    pred_statuses = Counter()
    act_statuses = Counter()
    confusion: Counter[tuple[str, str]] = Counter()

    for as_of in dates:
        res = generate_cash_forecast(db, company_id, as_of=as_of)
        p_in7 = float(sum(d["expected_inflow"] for d in res["series"][:7]))
        p_out7 = float(sum(d["expected_outflow"] for d in res["series"][:7]))
        p_in30 = float(sum(d["expected_inflow"] for d in res["series"]))
        p_out30 = float(sum(d["expected_outflow"] for d in res["series"]))
        p7 = float(res["net_7d"])
        p30 = float(res["net_30d"])

        a_in7, a_out7, a7 = _actual_flows(db, company_id, as_of + timedelta(days=1), as_of + timedelta(days=7))
        a_in30, a_out30, a30 = _actual_flows(db, company_id, as_of + timedelta(days=1), as_of + timedelta(days=30))
        inv_30 = _actual_invoice_receipts(db, company_id, as_of + timedelta(days=1), as_of + timedelta(days=30))

        # Naive trailing baselines (strictly <= as_of)
        _, _, t7 = _actual_flows(db, company_id, as_of - timedelta(days=6), as_of)
        _, _, t30 = _actual_flows(db, company_id, as_of - timedelta(days=29), as_of)

        p_st = res["status"]
        a_st = _actual_status(a7, a30)
        pred_statuses[p_st] += 1
        act_statuses[a_st] += 1
        confusion[(p_st, a_st)] += 1

        p7_list.append(p7); a7_list.append(a7)
        p30_list.append(p30); a30_list.append(a30)
        pin7_list.append(p_in7); ain7_list.append(a_in7); pout7_list.append(p_out7); aout7_list.append(a_out7)
        pin30_list.append(p_in30); ain30_list.append(a_in30); pout30_list.append(p_out30); aout30_list.append(a_out30)
        inv30_list.append(inv_30)
        b_trail7.append(t7); b_trail30.append(t30)

        print(
            f"{as_of.isoformat()} | {p_in7:10,.0f} | {a_in7:10,.0f} | {p_out7:10,.0f} | {a_out7:10,.0f} | "
            f"{p_in30:10,.0f} | {a_in30:10,.0f} | {p_out30:10,.0f} | {a_out30:10,.0f} | "
            f"{inv_30:10,.0f} | {p_st:<7} | {a_st:<7}"
        )

    n = len(dates)
    mae7 = sum(abs(p - a) for p, a in zip(p7_list, a7_list)) / n
    mae30 = sum(abs(p - a) for p, a in zip(p30_list, a30_list)) / n
    mean_abs_a7 = sum(abs(a) for a in a7_list) / n
    mean_abs_a30 = sum(abs(a) for a in a30_list) / n

    b_trail_mae7 = sum(abs(b - a) for b, a in zip(b_trail7, a7_list)) / n
    b_trail_mae30 = sum(abs(b - a) for b, a in zip(b_trail30, a30_list)) / n
    b_zero_mae7 = mean_abs_a7
    b_zero_mae30 = mean_abs_a30

    sign7 = sum((p >= 0) == (a >= 0) for p, a in zip(p7_list, a7_list))
    sign30 = sum((p >= 0) == (a >= 0) for p, a in zip(p30_list, a30_list))

    print("-" * 145)
    print(f"Inflow 7d  mean pred={sum(pin7_list)/n:,.0f} vs actual={sum(ain7_list)/n:,.0f} | bias={(sum(pin7_list)-sum(ain7_list))/n:,.0f}")
    print(f"Outflow 7d mean pred={sum(pout7_list)/n:,.0f} vs actual={sum(aout7_list)/n:,.0f} | bias={(sum(pout7_list)-sum(aout7_list))/n:,.0f}")
    print(f"Inflow 30d mean pred={sum(pin30_list)/n:,.0f} vs actual={sum(ain30_list)/n:,.0f} | bias={(sum(pin30_list)-sum(ain30_list))/n:,.0f}")
    print(f"Outflow 30d mean pred={sum(pout30_list)/n:,.0f} vs actual={sum(aout30_list)/n:,.0f} | bias={(sum(pout30_list)-sum(aout30_list))/n:,.0f}")
    print(f"Scale reconciliation (30d): sum(settled_invoices)={sum(inv30_list):,.0f}, sum(cash_flows_inflow)={sum(ain30_list):,.0f}, ratio={sum(inv30_list)/sum(ain30_list):.4f}")
    print(f"Net 7d  bias={(sum(p7_list)-sum(a7_list))/n:,.0f} | MAE=₹{mae7:,.0f} ({mae7/mean_abs_a7*100:.1f}% of mean |actual|) | sign_agree={sign7}/{n}")
    print(f"Net 30d bias={(sum(p30_list)-sum(a30_list))/n:,.0f} | MAE=₹{mae30:,.0f} ({mae30/mean_abs_a30*100:.1f}% of mean |actual|) | sign_agree={sign30}/{n}")
    print(f"Baselines 7d  MAE: trailing={b_trail_mae7:,.0f}, zero={b_zero_mae7:,.0f} | forecast={mae7:,.0f}")
    print(f"Baselines 30d MAE: trailing={b_trail_mae30:,.0f}, zero={b_zero_mae30:,.0f} | forecast={mae30:,.0f}")
    print(f"Predicted status: {dict(pred_statuses)} | Actual status: {dict(act_statuses)}")
    print("Confusion (pred, actual):", dict(confusion))

    tp = confusion[("URGENT", "URGENT")]
    fp = confusion[("URGENT", "WATCH")] + confusion[("URGENT", "HEALTHY")]
    fn = confusion[("WATCH", "URGENT")] + confusion[("HEALTHY", "URGENT")]
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    acc = sum(1 for (ps, ac), cnt in confusion.items() if (ps == "URGENT") == (ac == "URGENT") for _ in range(cnt)) / n
    print(f"URGENT precision={prec:.3f} ({tp}/{tp+fp}), recall={rec:.3f} ({tp}/{tp+fn}), URGENT/not-URGENT accuracy={acc:.3f} ({int(round(acc*n))}/{n})")


def main() -> None:
    db = SessionLocal()
    try:
        company = db.query(Company).first()
        if not company:
            raise RuntimeError("No company found in database.")
        print("payments table rows:", db.query(func.count(Payment.payment_id)).scalar())
        run_eval(db, company.id, _month_end_dates_2013_2015(), "EMPIRICAL SURVIVAL + PIPELINE - 26 MONTH-ENDS")
    finally:
        db.close()


if __name__ == "__main__":
    main()
