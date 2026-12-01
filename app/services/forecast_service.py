from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.business_rules import get_business_rule
from app.models.cash_flow import CashFlow
from app.models.forecast import Forecast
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
PIPELINE_LOOKBACK_DAYS = 90
MIN_SEASONAL_HISTORY_ROWS = 365


def _dom_bucket(d: date) -> str:
    if d.day <= 7:
        return "1-7"
    if d.day <= 14:
        return "8-14"
    if d.day <= 21:
        return "15-21"
    return "22-end"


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


def _compute_empirical_timing(
    db: Session,
    company_id: int,
    as_of: date,
) -> tuple[int, float, dict[int, float], dict[int, float], dict[int, float]]:
    """Estimate empirical timing PMFs strictly from settled invoices <= as_of.

    Returns:
      - avg_late_days (int)
      - hist_late_rate (float)
      - on_time_pmf: {settled_date - due_date: prob} for is_late=False
      - late_pmf: {settled_date - due_date: prob} for is_late=True
      - issue_to_settle_pmf: {settled_date - invoice_date: prob} for all settled
    """
    settled_rows = (
        db.query(
            Invoice.invoice_date,
            Invoice.due_date,
            Invoice.settled_date,
            Invoice.is_late,
            Invoice.days_late,
        )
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
        return 0, 0.0, {0: 1.0}, {0: 1.0}, {}

    total = len(settled_rows)
    on_time_counts: Counter[int] = Counter()
    late_counts: Counter[int] = Counter()
    issue_to_settle_counts: Counter[int] = Counter()
    late_days_vals: list[int] = []
    late_total = 0

    for inv_date, due_date, settled_date, is_late, days_late in settled_rows:
        offset = (settled_date - due_date).days
        tts = (settled_date - inv_date).days
        if tts >= 0:
            issue_to_settle_counts[tts] += 1

        if bool(is_late):
            late_total += 1
            late_counts[offset] += 1
            if days_late is not None and int(days_late) > 0:
                late_days_vals.append(int(days_late))
        else:
            on_time_counts[offset] += 1

    hist_late_rate = late_total / total
    avg_late_days = (
        int(round(sum(late_days_vals) / len(late_days_vals)))
        if late_days_vals
        else 0
    )

    def _normalize(counts: Counter[int], fallback: dict[int, float]) -> dict[int, float]:
        s = sum(counts.values())
        if s == 0:
            return fallback
        return {k: v / s for k, v in counts.items()}

    on_time_pmf = _normalize(on_time_counts, {0: 1.0})
    late_pmf = _normalize(late_counts, {max(1, avg_late_days): 1.0})
    issue_to_settle_pmf = _normalize(issue_to_settle_counts, {})
    return avg_late_days, hist_late_rate, on_time_pmf, late_pmf, issue_to_settle_pmf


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


def _get_outflow_calendar_profile(
    db: Session,
    company_id: int,
    as_of: date,
) -> tuple[Decimal, Optional[dict[str, float]], Optional[dict[int, float]], float, bool]:
    """Return (trailing_daily_mean, dom_factors, wd_factors, joint_norm, used_seasonal).

    Estimates day-of-month bucket and weekday multiplicative factors strictly from
    cash_flows <= as_of when >= 365 rows exist; otherwise falls back to flat mean.
    """
    trailing_mean = _get_trailing_daily_outflow(db, company_id, as_of)
    hist_rows = (
        db.query(CashFlow.date, CashFlow.outflow_actual)
        .filter(
            CashFlow.company_id == company_id,
            CashFlow.date <= as_of,
        )
        .all()
    )
    if len(hist_rows) < MIN_SEASONAL_HISTORY_ROWS:
        return trailing_mean, None, None, 1.0, False

    overall_sum = sum(float(r[1] or 0) for r in hist_rows)
    overall_mean = overall_sum / len(hist_rows)
    if overall_mean <= 0.0:
        return trailing_mean, None, None, 1.0, False

    dom_sums: Counter[str] = Counter()
    dom_cnts: Counter[str] = Counter()
    wd_sums: Counter[int] = Counter()
    wd_cnts: Counter[int] = Counter()

    for d, out_val in hist_rows:
        val = float(out_val or 0)
        b = _dom_bucket(d)
        w = d.weekday()
        dom_sums[b] += val
        dom_cnts[b] += 1
        wd_sums[w] += val
        wd_cnts[w] += 1

    dom_factors = {
        b: (dom_sums[b] / dom_cnts[b]) / overall_mean if dom_cnts[b] > 0 else 1.0
        for b in ("1-7", "8-14", "15-21", "22-end")
    }
    wd_factors = {
        w: (wd_sums[w] / wd_cnts[w]) / overall_mean if wd_cnts[w] > 0 else 1.0
        for w in range(7)
    }

    # Normalize product so average combined factor over historical days equals 1.0
    joint_sum = sum(dom_factors[_dom_bucket(d)] * wd_factors[d.weekday()] for d, _ in hist_rows)
    joint_norm = joint_sum / len(hist_rows) if joint_sum > 0 else 1.0
    return trailing_mean, dom_factors, wd_factors, joint_norm, True


def _get_trailing_daily_issuance(
    db: Session,
    company_id: int,
    as_of: date,
) -> Decimal:
    """Compute trailing 90-day mean daily invoice issuance (invoice_date <= as_of)."""
    window_start = as_of - timedelta(days=PIPELINE_LOOKBACK_DAYS - 1)
    rows = (
        db.query(Invoice.invoice_amount)
        .join(Supplier, Invoice.supplier_id == Supplier.supplier_id)
        .filter(
            Supplier.company_id == company_id,
            Invoice.invoice_date >= window_start,
            Invoice.invoice_date <= as_of,
        )
        .all()
    )
    if not rows:
        return Decimal("0.00")

    total_issued = sum((_decimal(r[0]) for r in rows), Decimal("0.00"))
    return total_issued / Decimal(PIPELINE_LOOKBACK_DAYS)


def generate_cash_forecast(
    db: Session,
    company_id: int,
    as_of: Optional[date] = None,
) -> dict:
    """Generate a 30-day cash flow forecast strictly in INR (Decimal) as of business date."""
    as_of_date = as_of or get_business_as_of_date(db)
    horizon_start = as_of_date + timedelta(days=1)
    horizon_end = as_of_date + timedelta(days=HORIZON_DAYS)

    forecast_rules = get_business_rule(db, "forecast") or {}
    include_pipeline = bool(forecast_rules.get("include_pipeline", True))

    opening_balance, min_cash_buffer, balance_from_data = _get_opening_balance_and_buffer(
        db=db,
        company_id=company_id,
        as_of=as_of_date,
    )
    avg_late_days, hist_late_rate, on_time_pmf, late_pmf, issue_to_settle_pmf = _compute_empirical_timing(
        db=db,
        company_id=company_id,
        as_of=as_of_date,
    )
    daily_outflow, dom_factors, wd_factors, joint_norm, used_seasonal = _get_outflow_calendar_profile(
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

    open_inflow_by_date: dict[date, Decimal] = {
        as_of_date + timedelta(days=offset): Decimal("0.00")
        for offset in range(1, HORIZON_DAYS + 1)
    }
    pipeline_inflow_by_date: dict[date, Decimal] = {
        as_of_date + timedelta(days=offset): Decimal("0.00")
        for offset in range(1, HORIZON_DAYS + 1)
    }

    model_used = True
    all_offsets = set(on_time_pmf.keys()) | set(late_pmf.keys())

    for inv in open_invoices:
        amount = _decimal(inv.invoice_amount)
        p_late = _predict_invoice_late_prob(db, inv.invoice_id)
        if p_late is None:
            model_used = False
            p_late = hist_late_rate

        # Mix empirical on-time & late offset PMFs by P(late), conditioned on survival (due_date + offset > as_of)
        surviving: list[tuple[date, float]] = []
        for off in all_offsets:
            pay_date = inv.due_date + timedelta(days=off)
            if pay_date > as_of_date:
                w = (1.0 - p_late) * on_time_pmf.get(off, 0.0) + p_late * late_pmf.get(off, 0.0)
                if w > 0.0:
                    surviving.append((pay_date, w))

        total_w = sum(w for _, w in surviving)
        if total_w <= 0.0:
            # Extremely overdue past all empirical offsets -> assign to day 1 (as_of + 1d)
            if horizon_start <= horizon_end:
                open_inflow_by_date[horizon_start] += amount
        else:
            for pay_date, w in surviving:
                if horizon_start <= pay_date <= horizon_end:
                    open_inflow_by_date[pay_date] += amount * Decimal(str(w / total_w))

    # Pipeline inflow (invoices not yet issued as of as_of)
    daily_issuance = Decimal("0.00")
    if include_pipeline and issue_to_settle_pmf:
        daily_issuance = _get_trailing_daily_issuance(db, company_id, as_of_date)
        if daily_issuance > Decimal("0.00"):
            for issue_day in range(1, HORIZON_DAYS + 1):
                issue_date = as_of_date + timedelta(days=issue_day)
                for tts, prob in issue_to_settle_pmf.items():
                    pay_date = issue_date + timedelta(days=tts)
                    if horizon_start <= pay_date <= horizon_end:
                        pipeline_inflow_by_date[pay_date] += daily_issuance * Decimal(str(prob))

    daily_series = []
    cumulative = opening_balance
    net_7d = Decimal("0.00")
    net_30d = Decimal("0.00")
    min_balance_30d: Optional[Decimal] = None

    for day_idx in range(1, HORIZON_DAYS + 1):
        d = as_of_date + timedelta(days=day_idx)
        open_in = _quantize_inr(open_inflow_by_date[d])
        pipe_in = _quantize_inr(pipeline_inflow_by_date[d])
        exp_in = _quantize_inr(open_in + pipe_in)
        if used_seasonal and dom_factors is not None and wd_factors is not None:
            factor = dom_factors[_dom_bucket(d)] * wd_factors[d.weekday()] / joint_norm
            exp_out = _quantize_inr(daily_outflow * Decimal(str(factor)))
        else:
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
            "open_invoice_inflow": open_in,
            "pipeline_inflow": pipe_in,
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
            f"Daily expected outflow projected using empirical day-of-month and weekday seasonal profile "
            f"applied to trailing {TRAILING_OUTFLOW_DAYS}-day mean (₹{daily_outflow:,.2f}/day)."
            if used_seasonal
            else f"WARNING: fewer than {MIN_SEASONAL_HISTORY_ROWS} days of cash_flows <= as_of; "
            f"falling back to flat trailing {TRAILING_OUTFLOW_DAYS}-day mean outflow (₹{daily_outflow:,.2f}/day)."
        ),
        (
            "Open invoice inflows spread using empirical (settled_date - due_date) distributions for on-time and late "
            "invoices (<= as_of), mixed by P(late) and survival-conditioned on due_date + offset > as_of."
        ),
        (
            f"pipeline (not yet issued): enabled via forecast.include_pipeline=True using trailing {PIPELINE_LOOKBACK_DAYS}-day "
            f"mean daily issuance (₹{daily_issuance:,.2f}/day) * empirical (settled_date - invoice_date) PMF."
            if include_pipeline
            else "pipeline (not yet issued): disabled via forecast.include_pipeline=False."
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
        "include_pipeline": include_pipeline,
        "net_7d": net_7d,
        "net_30d": net_30d,
        "min_balance_30d": min_balance_30d,
        "status": status,
        "model_used": model_used,
        "assumptions": assumptions,
        "series": daily_series,
    }


def save_forecast(
    db: Session,
    company_id: int,
    result: dict,
) -> list[Forecast]:
    """Idempotently upsert 7-day and 30-day Forecast rows for company_id + as_of."""
    forecast_date: date = result["as_of"]
    series = result["series"]
    min_buffer: Decimal = result["min_cash_buffer"]
    status_val: str = result["status"]
    model_version = "forecast_v1+payment_risk_v1" if result["model_used"] else "forecast_v1"

    serialized_series = [
        {
            "date": pt["date"].isoformat(),
            "open_invoice_inflow": str(pt["open_invoice_inflow"]),
            "pipeline_inflow": str(pt["pipeline_inflow"]),
            "expected_inflow": str(pt["expected_inflow"]),
            "expected_outflow": str(pt["expected_outflow"]),
            "net": str(pt["net"]),
            "cumulative_balance": str(pt["cumulative_balance"]),
        }
        for pt in series
    ]

    detail_payload = {
        "daily_series": serialized_series,
        "assumptions": list(result["assumptions"]),
        "model_used": bool(result["model_used"]),
        "avg_late_days": int(result["avg_late_days"]),
        "opening_balance": str(result["opening_balance"]),
        "min_cash_buffer": str(min_buffer),
        "buffer_gap": str(result["buffer_gap"]),
        "daily_outflow": str(result["daily_outflow"]),
        "include_pipeline": bool(result.get("include_pipeline", True)),
    }

    saved_rows: list[Forecast] = []
    for horizon in (7, 30):
        slice_pts = series[:horizon]
        exp_in = _quantize_inr(sum((pt["expected_inflow"] for pt in slice_pts), Decimal("0.00")))
        exp_out = _quantize_inr(sum((pt["expected_outflow"] for pt in slice_pts), Decimal("0.00")))
        net_liq = _quantize_inr(exp_in - exp_out)
        min_closing = min((pt["cumulative_balance"] for pt in slice_pts), default=result["opening_balance"])
        liq_gap = _quantize_inr(max(Decimal("0.00"), min_buffer - min_closing))

        existing = (
            db.query(Forecast)
            .filter(
                Forecast.company_id == company_id,
                Forecast.forecast_date == forecast_date,
                Forecast.horizon_days == horizon,
            )
            .first()
        )
        if existing is None:
            row = Forecast(
                company_id=company_id,
                forecast_date=forecast_date,
                horizon_days=horizon,
                expected_inflow=exp_in,
                expected_outflow=exp_out,
                net_liquidity=net_liq,
                liquidity_gap=liq_gap,
                status=status_val,
                confidence_score=None,
                model_version=model_version,
                detail=detail_payload,
            )
            db.add(row)
        else:
            row = existing
            row.expected_inflow = exp_in
            row.expected_outflow = exp_out
            row.net_liquidity = net_liq
            row.liquidity_gap = liq_gap
            row.status = status_val
            row.confidence_score = None
            row.model_version = model_version
            row.detail = detail_payload
            db.add(row)

        saved_rows.append(row)

    db.commit()
    for row in saved_rows:
        db.refresh(row)
    return saved_rows


def get_latest_forecasts(
    db: Session,
    company_id: int,
) -> list[Forecast]:
    """Return the latest persisted Forecast rows (7d, 30d) for company_id."""
    latest = (
        db.query(Forecast.forecast_date)
        .filter(Forecast.company_id == company_id)
        .order_by(Forecast.forecast_date.desc())
        .first()
    )
    if not latest:
        return []

    latest_date = latest[0]
    return (
        db.query(Forecast)
        .filter(
            Forecast.company_id == company_id,
            Forecast.forecast_date == latest_date,
        )
        .order_by(Forecast.horizon_days.asc())
        .all()
    )
