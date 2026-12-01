from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core.business_rules import (
    get_business_rule,
    is_invoice_discount_eligible,
    calculate_discount_amounts,
    is_human_approval_required,
)
from app.core.clock import business_today
from app.models.business_rule import BusinessRule
from app.models.buyer import Buyer
from app.models.discount_offer import DiscountOffer
from app.models.forecast import Forecast
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.schemas.forecast import ACCURACY_NOTE
from app.services.forecast_service import generate_cash_forecast
from app.services.prediction import (
    build_features_from_invoice,
    predict_late_payment_features,
)


ACTIVE_BUDGET_STATUSES = ("recommended", "offered", "accepted")
CENT = Decimal("0.01")
RATE_GRID = (Decimal("0.005"), Decimal("0.010"), Decimal("0.015"))
MAX_P_ACCEPT = Decimal("0.95")
ON_TIME_FILTER_THRESHOLD = 0.90


def _decimal(value: Any) -> Decimal:
    return Decimal(str(value or 0))


def _week_bounds(today: date) -> tuple[date, date]:
    week_start = today - timedelta(days=today.weekday())
    return week_start, week_start + timedelta(days=6)


def _resolve_company_urgency(
    db: Session,
    company_id: int,
    today: date,
) -> dict:
    """Resolve liquidity urgency using the 4-step precedence order:
    (a) manual override ('override')
    (b) latest persisted Forecast <= today ('persisted')
    (c) in-memory generate_cash_forecast ('computed')
    (d) safe fallback HEALTHY ('none')
    """
    override_raw = get_business_rule(db, "forecast.urgency_override")
    override_val = (
        override_raw.strip().upper()
        if isinstance(override_raw, str) and override_raw.strip()
        else None
    )
    override_reason: Optional[str] = None
    if override_val in ("URGENT", "WATCH", "HEALTHY"):
        rule_rec = (
            db.query(BusinessRule)
            .filter(BusinessRule.rule_key == "forecast.urgency_override")
            .first()
        )
        override_reason = rule_rec.description if rule_rec else None

    latest_date_row = (
        db.query(Forecast.forecast_date)
        .filter(
            Forecast.company_id == company_id,
            Forecast.forecast_date <= today,
        )
        .order_by(Forecast.forecast_date.desc())
        .first()
    )
    persisted_rows = []
    if latest_date_row:
        persisted_rows = (
            db.query(Forecast)
            .filter(
                Forecast.company_id == company_id,
                Forecast.forecast_date == latest_date_row[0],
            )
            .order_by(Forecast.horizon_days.asc(), Forecast.id.desc())
            .all()
        )

    def _extract_persisted_metrics(rows: list[Forecast]) -> tuple[Optional[Decimal], Optional[Decimal], Optional[Decimal], str]:
        by_h = {r.horizon_days: r for r in rows}
        r30 = by_h.get(30) or rows[0]
        r7 = by_h.get(7)
        net_7d = _decimal(r7.net_liquidity) if r7 else None
        net_30d = _decimal(r30.net_liquidity) if 30 in by_h else None
        detail = r30.detail or {}
        buf_raw = detail.get("buffer_gap")
        buf_gap = _decimal(buf_raw) if buf_raw is not None else None
        return net_7d, net_30d, buf_gap, r30.status

    if override_val in ("URGENT", "WATCH", "HEALTHY"):
        if persisted_rows:
            net_7d, net_30d, buf_gap, fc_status = _extract_persisted_metrics(persisted_rows)
        else:
            try:
                fc = generate_cash_forecast(db=db, company_id=company_id, as_of=today)
                net_7d, net_30d, buf_gap, fc_status = (
                    fc["net_7d"],
                    fc["net_30d"],
                    fc["buffer_gap"],
                    fc["status"],
                )
            except Exception:
                net_7d = net_30d = buf_gap = None
                fc_status = "HEALTHY"
        return {
            "status": override_val,
            "forecast_status": fc_status,
            "effective_status": override_val,
            "is_urgent": override_val == "URGENT",
            "urgency_source": "override",
            "override_active": True,
            "override_reason": override_reason,
            "net_7d": net_7d,
            "net_30d": net_30d,
            "buffer_gap": buf_gap,
            "accuracy_note": ACCURACY_NOTE,
        }

    if persisted_rows:
        net_7d, net_30d, buf_gap, p_status = _extract_persisted_metrics(persisted_rows)
        return {
            "status": p_status,
            "forecast_status": p_status,
            "effective_status": p_status,
            "is_urgent": p_status == "URGENT",
            "urgency_source": "persisted",
            "override_active": False,
            "override_reason": None,
            "net_7d": net_7d,
            "net_30d": net_30d,
            "buffer_gap": buf_gap,
            "accuracy_note": ACCURACY_NOTE,
        }

    try:
        fc = generate_cash_forecast(db=db, company_id=company_id, as_of=today)
        return {
            "status": fc["status"],
            "forecast_status": fc["status"],
            "effective_status": fc["status"],
            "is_urgent": fc["status"] == "URGENT",
            "urgency_source": "computed",
            "override_active": False,
            "override_reason": None,
            "net_7d": fc["net_7d"],
            "net_30d": fc["net_30d"],
            "buffer_gap": fc["buffer_gap"],
            "accuracy_note": ACCURACY_NOTE,
        }
    except Exception:
        return {
            "status": "HEALTHY",
            "forecast_status": "HEALTHY",
            "effective_status": "HEALTHY",
            "is_urgent": False,
            "urgency_source": "none",
            "override_active": False,
            "override_reason": None,
            "net_7d": None,
            "net_30d": None,
            "buffer_gap": None,
            "accuracy_note": ACCURACY_NOTE,
        }


def _get_company_urgency_with_source(
    db: Session,
    company_id: int,
    today: date,
) -> tuple[bool, str]:
    """Use the 4-step urgency resolution order."""
    resolved = _resolve_company_urgency(db, company_id, today)
    return resolved["is_urgent"], resolved["urgency_source"]


def _get_company_urgency(
    db: Session,
    company_id: int,
    today: date,
) -> bool:
    """Backward-compatible wrapper returning only the urgent boolean."""
    urgent, _ = _get_company_urgency_with_source(db, company_id, today)
    return urgent


def _get_tier_cap(
    tier: str,
    urgent: bool,
    tier_rules: dict,
) -> Decimal:
    normalized_tier = (tier or "").strip().upper()

    if normalized_tier == "A":
        value = tier_rules.get("A", 0.015)
    elif normalized_tier == "B":
        value = tier_rules.get("B", 0.01)
    elif normalized_tier == "C":
        value = (
            tier_rules.get("C_urgent_max", 0.01)
            if urgent
            else tier_rules.get("C", 0.005)
        )
    else:
        value = 0

    return _decimal(value)


def _get_cooldown_buyers(
    db: Session,
    company_id: int,
    today: date,
    cooldown_days: int,
) -> set[str]:
    cutoff = today - timedelta(days=cooldown_days)

    rows = (
        db.query(DiscountOffer.buyer_id)
        .join(Invoice, DiscountOffer.invoice_id == Invoice.invoice_id)
        .join(Supplier, Invoice.supplier_id == Supplier.supplier_id)
        .filter(
            Supplier.company_id == company_id,
            DiscountOffer.offer_date >= cutoff,
            DiscountOffer.offer_date <= today,
            DiscountOffer.status.in_(ACTIVE_BUDGET_STATUSES),
        )
        .distinct()
        .all()
    )

    return {row[0] for row in rows}


def _get_existing_weekly_allocation(
    db: Session,
    company_id: int,
    week_start: date,
    week_end: date,
) -> Decimal:
    total = (
        db.query(DiscountOffer.discount_amount)
        .join(Invoice, DiscountOffer.invoice_id == Invoice.invoice_id)
        .join(Supplier, Invoice.supplier_id == Supplier.supplier_id)
        .filter(
            Supplier.company_id == company_id,
            DiscountOffer.offer_date >= week_start,
            DiscountOffer.offer_date <= week_end,
            DiscountOffer.status.in_(ACTIVE_BUDGET_STATUSES),
        )
        .all()
    )

    return sum((_decimal(row[0]) for row in total), Decimal("0.00"))


def _predict_invoice_late_prob(db: Session, invoice_id: int) -> Optional[float]:
    """Fetch P(late) from the served payment_risk_v1 model; return None if unavailable."""
    try:
        features = build_features_from_invoice(invoice_id=invoice_id, db=db)
        pred = predict_late_payment_features(
            invoice_id=invoice_id,
            features=features,
            db=db,
        )
        return float(pred.late_probability)
    except Exception:
        return None


def score_invoice_ebv(
    invoice_amount: Decimal,
    p_late: float,
    responsiveness: Decimal,
    tier_cap: Decimal,
    delay_cost_factor: Decimal,
    p_accept_scale: Decimal,
) -> Optional[dict]:
    """Evaluate allowed grid rates <= tier_cap and return the rate maximizing EBV.

    Returns None when no feasible rate yields EBV > 0.
    """
    feasible_rates = [r for r in RATE_GRID if r <= tier_cap]
    if not feasible_rates:
        return None

    expected_benefit = invoice_amount * Decimal(str(p_late)) * delay_cost_factor
    best: Optional[dict] = None

    for rate in feasible_rates:
        discount_cost = invoice_amount * rate
        p_accept = min(MAX_P_ACCEPT, responsiveness * rate / p_accept_scale)
        ebv = p_accept * (expected_benefit - discount_cost)

        if best is None or ebv > best["ebv"]:
            best = {
                "rate": rate,
                "expected_benefit": expected_benefit.quantize(CENT, rounding=ROUND_HALF_UP),
                "discount_cost": discount_cost.quantize(CENT, rounding=ROUND_HALF_UP),
                "p_accept": p_accept.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
                "ebv": ebv.quantize(CENT, rounding=ROUND_HALF_UP),
                "raw_ebv": ebv,
            }

    if best is None or best["raw_ebv"] <= Decimal("0"):
        return None

    return best


def generate_discount_recommendations(
    db: Session,
    company_id: int,
) -> dict:
    """
    Generate company-scoped discount recommendations without persisting offers.
    Uses payment_risk_v1 P(late) + EBV optimization, falling back to rule-based
    tier-cap rates if the ML model is unavailable.
    """
    today = business_today()
    week_start, week_end = _week_bounds(today)

    eligibility_rules = get_business_rule(db, "discount_eligibility") or {}
    tier_rules = get_business_rule(db, "tier_max_discounts") or {}
    approval_rules = get_business_rule(db, "human_approval_thresholds") or {}
    budget_rules = get_business_rule(db, "weekly_budget_formula") or {}
    optimizer_rules = get_business_rule(db, "optimizer") or {}
    cooldown_days = int(
        get_business_rule(db, "buyer_offer_cooldown_days") or 14
    )

    delay_cost_factor = _decimal(optimizer_rules.get("delay_cost_factor"))
    p_accept_scale = _decimal(optimizer_rules.get("p_accept_scale"))

    liquidity_ctx = _resolve_company_urgency(db, company_id, today)
    urgent = liquidity_ctx["is_urgent"]
    urgency_source = liquidity_ctx["urgency_source"]

    invoices = (
        db.query(Invoice, Buyer)
        .join(Buyer, Invoice.buyer_id == Buyer.buyer_id)
        .join(Supplier, Invoice.supplier_id == Supplier.supplier_id)
        .filter(
            Supplier.company_id == company_id,
            Invoice.invoice_status == "open",
        )
        .all()
    )

    cooldown_buyers = _get_cooldown_buyers(
        db, company_id, today, cooldown_days
    )

    eligible_items = []
    eligible_invoice_total = Decimal("0.00")
    excluded = []

    min_amount = _decimal(
        eligibility_rules.get("min_invoice_amount", 50000)
    )
    min_days = int(eligibility_rules.get("min_days_to_due", 10))

    for invoice, buyer in invoices:
        days_until_due = (invoice.due_date - today).days

        eligible, reasons = is_invoice_discount_eligible(
            invoice_amount_inr=invoice.invoice_amount,
            days_until_due=days_until_due,
            is_disputed=invoice.disputed or buyer.disputed_flag,
            invoice_status=invoice.invoice_status,
            buyer_tier=buyer.tier or "",
            is_urgent=urgent,
            min_amount_thresh=min_amount,
        )

        if buyer.blacklisted:
            reasons.append("buyer_blacklisted")
            eligible = False

        if days_until_due < min_days:
            eligible = False
            if "days_until_due_less_than_10" not in reasons:
                reasons.append("days_until_due_less_than_10")

        if buyer.buyer_id in cooldown_buyers:
            reasons.append("buyer_cooldown_active")
            eligible = False

        if not eligible:
            excluded.append({
                "invoice_id": invoice.invoice_id,
                "buyer_id": buyer.buyer_id,
                "reasons": reasons,
            })
            continue

        tier_cap = _get_tier_cap(buyer.tier or "", urgent, tier_rules)

        if tier_cap <= 0:
            excluded.append({
                "invoice_id": invoice.invoice_id,
                "buyer_id": buyer.buyer_id,
                "reasons": ["invalid_or_missing_buyer_tier"],
            })
            continue

        eligible_invoice_total += _decimal(invoice.invoice_amount)

        eligible_items.append({
            "invoice": invoice,
            "buyer": buyer,
            "days_until_due": days_until_due,
            "tier_cap": tier_cap,
        })

    budget_pct = _decimal(
        budget_rules.get("pct_of_eligible_invoice_value", 0.015)
    )
    min_budget = _decimal(budget_rules.get("min_budget", 30000))
    max_budget = _decimal(budget_rules.get("max_budget", 100000))

    calculated_budget = (
        eligible_invoice_total * budget_pct
    ).quantize(CENT, rounding=ROUND_HALF_UP)

    weekly_budget = min(max(calculated_budget, min_budget), max_budget)

    existing_allocation = _get_existing_weekly_allocation(
        db, company_id, week_start, week_end
    )

    remaining_budget = max(
        Decimal("0.00"),
        weekly_budget - existing_allocation,
    )

    # Score eligible items using ML model if available; otherwise rule-based fallback.
    model_used = True
    scored_candidates = []

    for item in eligible_items:
        invoice = item["invoice"]
        buyer = item["buyer"]
        tier_cap = item["tier_cap"]
        inv_amount = _decimal(invoice.invoice_amount)

        p_late = _predict_invoice_late_prob(db, invoice.invoice_id)
        if p_late is None:
            model_used = False
            # Rule-based fallback rate on 0.5% grid <= tier_cap
            rate = (
                (tier_cap / Decimal("0.005")).to_integral_value(
                    rounding=ROUND_HALF_UP
                ) * Decimal("0.005")
            )
            rate = min(rate, tier_cap)
            amounts = calculate_discount_amounts(
                invoice_amount_inr=invoice.invoice_amount,
                discount_rate=rate,
            )
            scored_candidates.append({
                **item,
                "rate": rate,
                "amounts": amounts,
                "p_late": None,
                "on_time_probability": None,
                "expected_benefit": None,
                "discount_cost": None,
                "ebv": None,
                "p_accept": None,
                "delay_cost_factor_used": None,
                "ebv_per_rupee": Decimal("0"),
                "reasons": [
                    f"Tier {(buyer.tier or '').strip().upper()} cap {tier_cap * 100:.1f}%",
                    "model_unavailable_fallback",
                ],
            })
            continue

        on_time_prob = 1.0 - p_late
        if on_time_prob >= ON_TIME_FILTER_THRESHOLD and not urgent:
            excluded.append({
                "invoice_id": invoice.invoice_id,
                "buyer_id": buyer.buyer_id,
                "reasons": ["on_time_probability_gte_90"],
            })
            continue

        responsiveness = _decimal(getattr(buyer, "discount_responsiveness", 0))
        ebv_result = score_invoice_ebv(
            invoice_amount=inv_amount,
            p_late=p_late,
            responsiveness=responsiveness,
            tier_cap=tier_cap,
            delay_cost_factor=delay_cost_factor,
            p_accept_scale=p_accept_scale,
        )
        if ebv_result is None:
            excluded.append({
                "invoice_id": invoice.invoice_id,
                "buyer_id": buyer.buyer_id,
                "reasons": ["non_positive_ebv"],
            })
            continue

        rate = ebv_result["rate"]
        amounts = calculate_discount_amounts(
            invoice_amount_inr=invoice.invoice_amount,
            discount_rate=rate,
        )
        disc_amt = amounts["discount_amount"]
        ebv_per_rupee = (
            ebv_result["raw_ebv"] / disc_amt
            if disc_amt > Decimal("0")
            else Decimal("0")
        )
        tier_label = (buyer.tier or "").strip().upper()
        scored_candidates.append({
            **item,
            "rate": rate,
            "amounts": amounts,
            "p_late": p_late,
            "on_time_probability": on_time_prob,
            "expected_benefit": ebv_result["expected_benefit"],
            "discount_cost": ebv_result["discount_cost"],
            "ebv": ebv_result["ebv"],
            "p_accept": ebv_result["p_accept"],
            "delay_cost_factor_used": delay_cost_factor,
            "ebv_per_rupee": ebv_per_rupee,
            "reasons": [
                f"P(late)={p_late:.2f}",
                f"Tier {tier_label} cap {tier_cap * 100:.1f}%",
            ],
        })

    # Enforce MAX ONE offer per buyer per run (keep buyer's highest EBV).
    best_by_buyer: dict[str, dict] = {}
    for cand in scored_candidates:
        bid = cand["buyer"].buyer_id
        prev = best_by_buyer.get(bid)
        if prev is None:
            best_by_buyer[bid] = cand
            continue

        cand_ebv = cand["ebv"] if cand["ebv"] is not None else Decimal("0")
        prev_ebv = prev["ebv"] if prev["ebv"] is not None else Decimal("0")
        cand_key = (cand_ebv, -cand["days_until_due"], -cand["invoice"].invoice_id)
        prev_key = (prev_ebv, -prev["days_until_due"], -prev["invoice"].invoice_id)
        if cand_key > prev_key:
            excluded.append({
                "invoice_id": prev["invoice"].invoice_id,
                "buyer_id": bid,
                "reasons": ["one_offer_per_buyer_per_run"],
            })
            best_by_buyer[bid] = cand
        else:
            excluded.append({
                "invoice_id": cand["invoice"].invoice_id,
                "buyer_id": bid,
                "reasons": ["one_offer_per_buyer_per_run"],
            })

    unique_candidates = list(best_by_buyer.values())
    if model_used:
        unique_candidates.sort(
            key=lambda item: (
                -item["ebv_per_rupee"],
                item["invoice"].invoice_id,
            )
        )
    else:
        unique_candidates.sort(
            key=lambda item: (
                item["days_until_due"],
                -float(item["buyer"].discount_responsiveness or 0),
                item["invoice"].invoice_id,
            )
        )

    recommendations = []

    for item in unique_candidates:
        invoice = item["invoice"]
        buyer = item["buyer"]
        amounts = item["amounts"]
        discount_amount = amounts["discount_amount"]

        if discount_amount > remaining_budget:
            excluded.append({
                "invoice_id": invoice.invoice_id,
                "buyer_id": buyer.buyer_id,
                "reasons": ["weekly_budget_exhausted"],
            })
            continue

        requires_approval = is_human_approval_required(
            invoice_amount_inr=invoice.invoice_amount,
            discount_amount_inr=discount_amount,
            max_discount_thresh=approval_rules.get("max_discount_amount"),
            max_invoice_thresh=approval_rules.get("max_invoice_amount"),
        )

        rec_reasons = list(item["reasons"]) + ["within budget"]
        recommendations.append({
            "invoice_id": invoice.invoice_id,
            "buyer_id": buyer.buyer_id,
            "invoice_amount": amounts["invoice_amount"],
            "days_until_due": item["days_until_due"],
            "buyer_tier": buyer.tier,
            "offered_rate_pct": item["rate"],
            "discount_amount": discount_amount,
            "net_payable_if_accepted": amounts["net_payable_if_accepted"],
            "requires_approval": requires_approval,
            "status": "recommended",
            "p_late": item["p_late"],
            "on_time_probability": item["on_time_probability"],
            "expected_benefit": item["expected_benefit"],
            "discount_cost": item["discount_cost"],
            "ebv": item["ebv"],
            "p_accept": item["p_accept"],
            "delay_cost_factor_used": item["delay_cost_factor_used"],
            "reasons": rec_reasons,
        })

        remaining_budget -= discount_amount

    return {
        "business_date": today,
        "week_start": week_start,
        "week_end": week_end,
        "is_urgent": urgent,
        "urgency_source": urgency_source,
        "override_active": liquidity_ctx["override_active"],
        "model_used": model_used,
        "eligible_invoice_value": eligible_invoice_total,
        "weekly_budget": weekly_budget,
        "existing_allocation": existing_allocation,
        "new_recommendation_total": sum(
            (item["discount_amount"] for item in recommendations),
            Decimal("0.00"),
        ),
        "remaining_budget": remaining_budget,
        "recommendations": recommendations,
        "excluded_invoices": excluded,
        "liquidity": liquidity_ctx,
    }
