"""Back-test 30-day cash flow forecast against actual cash_flows net_cash_flow.

Note: payment_risk_v1 was trained on the historical dataset, so predictions on
these 2013-2015 dates are IN-SAMPLE.
"""

from collections import Counter
from datetime import date, timedelta
from pathlib import Path
import sys

from sqlalchemy import func

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.db.session import SessionLocal
from app.models.cash_flow import CashFlow
from app.models.company import Company
from app.services.forecast_service import generate_cash_forecast


def _month_end_dates_2013_2015() -> list[date]:
    dates = []
    for y in (2013, 2014, 2015):
        for m in range(1, 13):
            if y == 2015 and m > 3:
                break
            d = date(y, 12, 31) if m == 12 else date(y, m + 1, 1) - timedelta(days=1)
            if d <= date(2015, 3, 15):
                dates.append(d)
    return dates


def _weekly_dates_2013_2015() -> list[date]:
    """Every 7 days from first date with >=12 months history (2013-01-01) to 2015-03-15."""
    dates = []
    d = date(2013, 1, 1)
    while d <= date(2015, 3, 15):
        dates.append(d)
        d += timedelta(days=7)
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


def _actual_status(act_7d: float, act_30d: float) -> str:
    if act_7d < 0:
        return "URGENT"
    if act_30d < 0:
        return "WATCH"
    return "HEALTHY"


def _urgent_metrics(pred_is_urgent: list[bool], act_is_urgent: list[bool]) -> tuple[float, float, float]:
    tp = sum(1 for p, a in zip(pred_is_urgent, act_is_urgent) if p and a)
    fp = sum(1 for p, a in zip(pred_is_urgent, act_is_urgent) if p and not a)
    fn = sum(1 for p, a in zip(pred_is_urgent, act_is_urgent) if not p and a)
    acc = sum(1 for p, a in zip(pred_is_urgent, act_is_urgent) if p == a) / len(act_is_urgent)
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    return prec, rec, acc


def run_eval(db, company_id: int, dates: list[date], label: str) -> None:
    print(f"\n=== {label} ({len(dates)} dates) [NOTE: payment_risk_v1 is IN-SAMPLE] ===")

    p7_list, a7_list, p30_list, a30_list = [], [], [], []
    pin7_list, ain7_list, pout7_list, aout7_list = [], [], [], []
    pin30_list, ain30_list = [], []
    b_trail7, b_trail30 = [], []
    pred_statuses = Counter()
    act_statuses = Counter()
    confusion: Counter[tuple[str, str]] = Counter()

    for as_of in dates:
        res = generate_cash_forecast(db, company_id, as_of=as_of)
        p_in7 = float(sum(d["expected_inflow"] for d in res["series"][:7]))
        p_out7 = float(sum(d["expected_outflow"] for d in res["series"][:7]))
        p_in30 = float(sum(d["expected_inflow"] for d in res["series"]))
        p7 = float(res["net_7d"])
        p30 = float(res["net_30d"])

        a_in7, a_out7, a7 = _actual_flows(db, company_id, as_of + timedelta(days=1), as_of + timedelta(days=7))
        a_in30, _, a30 = _actual_flows(db, company_id, as_of + timedelta(days=1), as_of + timedelta(days=30))
        _, _, t7 = _actual_flows(db, company_id, as_of - timedelta(days=6), as_of)
        _, _, t30 = _actual_flows(db, company_id, as_of - timedelta(days=29), as_of)

        p_st = res["status"]
        a_st = _actual_status(a7, a30)
        pred_statuses[p_st] += 1
        act_statuses[a_st] += 1
        confusion[(p_st, a_st)] += 1

        p7_list.append(p7); a7_list.append(a7)
        p30_list.append(p30); a30_list.append(a30)
        pin7_list.append(p_in7); ain7_list.append(a_in7)
        pout7_list.append(p_out7); aout7_list.append(a_out7)
        pin30_list.append(p_in30); ain30_list.append(a_in30)
        b_trail7.append(t7); b_trail30.append(t30)

    n = len(dates)
    mae7 = sum(abs(p - a) for p, a in zip(p7_list, a7_list)) / n
    mae30 = sum(abs(p - a) for p, a in zip(p30_list, a30_list)) / n
    out7_mae = sum(abs(p - a) for p, a in zip(pout7_list, aout7_list)) / n
    mean_abs_a7 = sum(abs(a) for a in a7_list) / n
    mean_abs_a30 = sum(abs(a) for a in a30_list) / n

    b_trail_mae7 = sum(abs(b - a) for b, a in zip(b_trail7, a7_list)) / n
    b_trail_mae30 = sum(abs(b - a) for b, a in zip(b_trail30, a30_list)) / n

    sign7 = sum((p >= 0) == (a >= 0) for p, a in zip(p7_list, a7_list))
    sign30 = sum((p >= 0) == (a >= 0) for p, a in zip(p30_list, a30_list))

    print(f"Inflow 7d bias:  {(sum(pin7_list)-sum(ain7_list))/n:+,.0f} | Inflow 30d bias: {(sum(pin30_list)-sum(ain30_list))/n:+,.0f}")
    print(f"Outflow 7d bias: {(sum(pout7_list)-sum(aout7_list))/n:+,.0f} | Outflow 7d MAE: ₹{out7_mae:,.0f}")
    print(f"Net 7d  bias: {(sum(p7_list)-sum(a7_list))/n:+,.0f} | MAE: ₹{mae7:,.0f} ({mae7/mean_abs_a7*100:.1f}% of mean |actual|) | sign_agree={sign7}/{n}")
    print(f"Net 30d bias: {(sum(p30_list)-sum(a30_list))/n:+,.0f} | MAE: ₹{mae30:,.0f} ({mae30/mean_abs_a30*100:.1f}% of mean |actual|) | sign_agree={sign30}/{n}")
    print(f"MAE 7d  (forecast / trailing / zero): ₹{mae7:,.0f} / ₹{b_trail_mae7:,.0f} / ₹{mean_abs_a7:,.0f}")
    print(f"MAE 30d (forecast / trailing / zero): ₹{mae30:,.0f} / ₹{b_trail_mae30:,.0f} / ₹{mean_abs_a30:,.0f}")
    print(f"Predicted status: {dict(pred_statuses)} | Actual status: {dict(act_statuses)}")
    print(f"Confusion (pred, actual): {dict(confusion)}")

    act_urg = [a < 0 for a in a7_list]
    pred_urg = [p < 0 for p in p7_list]
    trail_urg = [t < 0 for t in b_trail7]
    for name, flags in [
        ("Forecast", pred_urg),
        ("Always-URGENT", [True] * n),
        ("Always-HEALTHY", [False] * n),
        ("Trailing 7d < 0", trail_urg),
    ]:
        pr, rc, ac = _urgent_metrics(flags, act_urg)
        print(f"  {name:<16} -> URGENT precision={pr:.3f}, recall={rc:.3f}, URGENT/not-URGENT acc={ac:.3f}")


def main() -> None:
    db = SessionLocal()
    try:
        company = db.query(Company).first()
        if not company:
            raise RuntimeError("No company found in database.")
        run_eval(db, company.id, _weekly_dates_2013_2015(), "WEEKLY DATES (2013-01-01 to 2015-03-15)")
        run_eval(db, company.id, _month_end_dates_2013_2015(), "26 MONTH-END DATES")
    finally:
        db.close()


if __name__ == "__main__":
    main()
