from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.business_rules import get_business_rule
from app.models.cash_flow import CashFlow
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.services.buyer_scoring import get_business_as_of_date
from app.services.prediction import (
    _predict_probability,
    build_features_from_invoice,
    load_payment_model,
)

CENT = Decimal("0.01")
HORIZON_DAYS = 30
TRAILING_OUTFLOW_DAYS = 30


def _decimal(value: Any) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _quantize_inr(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _predict_invoice_late_prob(
    db: Session,
    invoice_id: int,
) -> Optional[float]:
    """Return P(late) from payment_risk_v1 without mutating DB, or None if unavailable."""
    try:
        artifact = load_payment_model()
        features = build_features_from_invoice(invoice_id=invoice_id, db=db)
        prob, _, _, _, _ = _predict_probability(artifact, features)
        return float(prob)
    except Exception:
        return None


def _compute_historical_late_stats(
    db: Session,
    company_id: int,
    as_of: date,
) -> tuple[int, float]:
    """Compute (avg_late_days_int, historical_late_rate) from settled invoices <= as_of."""
    settled_rows = (
        db.query(Invoice.is_late, Invoice.days_late)
        .join(Supplier, Invoice.supplier_id == Supplier.supplier_id)
        .filter(
            Supplier.company_id == company_id,
            Invoice.invoice_date <= as_of,
            Invoice.settled_date.isnot(None),
            Invoice.settled_date <= as_of,
        )
        .all()
    )

    if not settled_rows:
        return 0, 0.0

    total = len(settled_rows)
    late_rows = [r for r in settled_rows if bool(r[0])]
    late_rate = len(late_rows) / total

    late_days_vals = [int(r[1]) for r in late_rows if r[1] is not None and int(r[1]) > 0]
    if not late_days_vals:
        return 0, late_rate

    avg_late_days = int(round(sum(late_days_vals) / len(late_days_vals)))
    return avg_late_days, late_rate


def _get_opening_balance_and_buffer(
    db: Session,
    company_id: int,
    as_of: date,
) -> tuple[Decimal, Decimal, bool]:
    """Return (opening_balance, min_cash_buffer, from_cash_flow_data)."""
    latest_cf = (
        db.query(CashFlow)
        .filter(
            CashFlow.company_id == company_id,
            CashFlow.date <= as_of,
        )
        .order_by(CashFlow.date.desc(), CashFlow.id.desc())
        .first()
    )
    if latest_cf is not None:
        return (
            _quantize_inr(_decimal(latest_cf.closing_balance)),
            _quantize_inr(_decimal(latest_cf.min_cash_buffer)),
            True,
        )

    forecast_rules = get_business_rule(db, "forecast") or {}
    fallback_opening = _quantize_inr(_decimal(forecast_rules.get("opening_balance", 0.0)))
    return fallback_opening, Decimal("0.00"), False


def _get_trailing_daily_outflow(
    db: Session,
    company_id: int,
    as_of: date,
) -> Decimal:
    """Compute trailing 30-day average daily outflow_actual on or before as_of."""
    window_start = as_of - timedelta(days=TRAILING_OUTFLOW_DAYS - 1)
    rows = (
        db.query(CashFlow.outflow_actual)
        .filter(
            CashFlow.company_id == company_id,
            CashFlow.date >= window_start,
            CashFlow.date <= as_of,
        )
        .all()
    )
    if not rows:
        return Decimal("0.00")

    total_outflow = sum((_decimal(r[0]) for r in rows), Decimal("0.00"))
    return _quantize_inr(total_outflow / Decimal(len(rows)))


def generate_cash_forecast(
    db: Session,
    company_id: int,
    as_of: Optional[date] = None,
) -> dict:
    """Generate a 30-day cash flow forecast strictly in INR (Decimal) as of business date."""
    as_of_date = as_of or get_business_as_of_date(db)
    horizon_start = as_of_date + timedelta(days=1)
    horizon_end = as_of_date + timedelta(days=HORIZON_DAYS)

    opening_balance, min_cash_buffer, balance_from_data = _get_opening_balance_and_buffer(
        db=db,
        company_id=company_id,
        as_of=as_of_date,
    )
    avg_late_days, hist_late_rate = _compute_historical_late_stats(
        db=db,
        company_id=company_id,
        as_of=as_of_date,
    )
    daily_outflow = _get_trailing_daily_outflow(
        db=db,
        company_id=company_id,
        as_of=as_of_date,
    )

    # Open as of as_of_date: invoice_date <= d AND (settled_date IS NULL OR settled_date > d)
    open_invoices = (
        db.query(Invoice)
        .join(Supplier, Invoice.supplier_id == Supplier.supplier_id)
        .filter(
            Supplier.company_id == company_id,
            Invoice.invoice_date <= as_of_date,
            or_(Invoice.settled_date.is_(None), Invoice.settled_date > as_of_date),
        )
        .all()
    )

    inflow_by_date: dict[date, Decimal] = {
        as_of_date + timedelta(days=offset): Decimal("0.00")
        for offset in range(1, HORIZON_DAYS + 1)
    }

    model_used = True

    for inv in open_invoices:
        amount = _decimal(inv.invoice_amount)
        p_late = _predict_invoice_late_prob(db, inv.invoice_id)
        if p_late is None:
            model_used = False
            p_late = hist_late_rate

        p_late_dec = Decimal(str(p_late))
        on_time_weight = Decimal("1") - p_late_dec

        if inv.due_date < as_of_date:
            # Overdue open invoices: use remaining expected delay max(as_of + 1d, due_date + avg_late_days)
            overdue_date = max(horizon_start, inv.due_date + timedelta(days=avg_late_days))
            if horizon_start <= overdue_date <= horizon_end:
                inflow_by_date[overdue_date] += amount * on_time_weight
                inflow_by_date[overdue_date] += amount * p_late_dec
        else:
            on_time_date = horizon_start if inv.due_date == as_of_date else inv.due_date
            late_date = inv.due_date + timedelta(days=avg_late_days)
            if horizon_start <= on_time_date <= horizon_end:
                inflow_by_date[on_time_date] += amount * on_time_weight
            if horizon_start <= late_date <= horizon_end:
                inflow_by_date[late_date] += amount * p_late_dec

    daily_series = []
    cumulative = opening_balance
    net_7d = Decimal("0.00")
    net_30d = Decimal("0.00")
    min_balance_30d: Optional[Decimal] = None

    for day_idx in range(1, HORIZON_DAYS + 1):
        d = as_of_date + timedelta(days=day_idx)
        exp_in = _quantize_inr(inflow_by_date[d])
        exp_out = daily_outflow
        net = _quantize_inr(exp_in - exp_out)
        cumulative = _quantize_inr(cumulative + net)

        if day_idx <= 7:
            net_7d += net
        net_30d += net

        if min_balance_30d is None or cumulative < min_balance_30d:
            min_balance_30d = cumulative

        daily_series.append({
            "date": d,
            "expected_inflow": exp_in,
            "expected_outflow": exp_out,
            "net": net,
            "cumulative_balance": cumulative,
        })

    net_7d = _quantize_inr(net_7d)
    net_30d = _quantize_inr(net_30d)
    min_balance_30d = min_balance_30d if min_balance_30d is not None else opening_balance

    # Locked status rule (business_rules.md section 7)
    if net_7d < Decimal("0.00"):
        status = "URGENT"
    elif net_30d < Decimal("0.00"):
        status = "WATCH"
    else:
        status = "HEALTHY"

    # Informational buffer gap (does NOT affect status)
    buffer_gap = _quantize_inr(opening_balance - min_cash_buffer)

    assumptions = [
        (
            "Opening balance taken from latest cash_flows.closing_balance <= as_of."
            if balance_from_data
            else "No cash_flows row <= as_of; opening balance defaulted from business_rules['forecast']['opening_balance']."
        ),
        (
            f"Daily expected outflow projected as trailing {TRAILING_OUTFLOW_DAYS}-day average "
            f"of cash_flows.outflow_actual (₹{daily_outflow:,.2f}/day) because no future outflows exist in cash_flows."
        ),
        (
            f"Overdue open invoices (due_date < as_of) are placed at max(as_of + 1d, due_date + avg_late_days) "
            f"(avg_late_days={avg_late_days} from historical settled late invoices)."
        ),
        (
            "Invoice P(late) predicted by payment_risk_v1."
            if model_used
            else f"Model unavailable; fallback P(late) set to historical settled late rate ({hist_late_rate:.4f})."
        ),
    ]

    return {
        "company_id": company_id,
        "as_of": as_of_date,
        "opening_balance": opening_balance,
        "min_cash_buffer": min_cash_buffer,
        "buffer_gap": buffer_gap,
        "avg_late_days": avg_late_days,
        "daily_outflow": daily_outflow,
        "net_7d": net_7d,
        "net_30d": net_30d,
        "min_balance_30d": min_balance_30d,
        "status": status,
        "model_used": model_used,
        "assumptions": assumptions,
        "series": daily_series,
    }
