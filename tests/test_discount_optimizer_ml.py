from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.session import Base
from app.models.buyer import Buyer
from app.models.company import Company
from app.models.forecast import Forecast
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.services import discount_optimizer
from app.services.discount_optimizer import generate_discount_recommendations

BUSINESS_DATE = date(2025, 3, 17)


@pytest.fixture
def ml_opt_db(monkeypatch):
    monkeypatch.setattr(settings, "REFERENCE_DATE", BUSINESS_DATE)

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()

    db.add(Company(id=1, name="Acme Supply", industry="Manufacturing"))
    db.commit()
    db.add(Supplier(supplier_id="SUP-1", name="Supplier 1", company_id=1, is_active=True))
    db.commit()

    yield db
    db.close()


def _add_buyer(db, buyer_id: str, tier: str, responsiveness: float):
    db.add(
        Buyer(
            buyer_id=buyer_id,
            country_code="IN",
            primary_supplier_id="SUP-1",
            credit_limit=Decimal("5000000.00"),
            tier=tier,
            blacklisted=False,
            disputed_flag=False,
            discount_responsiveness=Decimal(str(responsiveness)),
        )
    )
    db.commit()


def _add_invoice(db, invoice_id: int, buyer_id: str, amount: str, days_to_due: int = 20):
    db.add(
        Invoice(
            invoice_id=invoice_id,
            supplier_id="SUP-1",
            buyer_id=buyer_id,
            invoice_amount=Decimal(amount),
            invoice_date=BUSINESS_DATE - timedelta(days=5),
            due_date=BUSINESS_DATE + timedelta(days=days_to_due),
            invoice_status="open",
            disputed=False,
        )
    )
    db.commit()


def test_s1_high_p_late_tier_a_picks_highest_ebv_rate(ml_opt_db, monkeypatch):
    """S1: P(late)=0.70, Tier A (cap 1.5%), responsiveness=0.80, amount=100,000.

    Hand-checked arithmetic (delay_cost_factor=0.03, p_accept_scale=0.01):
      LiquidityBenefit = 100,000 * 0.70 * 0.03 = 2,100.00
      rate = 0.005: DiscountCost = 500,   p_accept = min(0.95, 0.8*0.005/0.01) = 0.40 -> EBV = 0.40 * (2100 - 500)  = 640.00
      rate = 0.010: DiscountCost = 1,000, p_accept = min(0.95, 0.8*0.010/0.01) = 0.80 -> EBV = 0.80 * (2100 - 1000) = 880.00  <-- MAX
      rate = 0.015: DiscountCost = 1,500, p_accept = min(0.95, 0.8*0.015/0.01) = 0.95 -> EBV = 0.95 * (2100 - 1500) = 570.00
    """
    _add_buyer(ml_opt_db, "B-S1", tier="A", responsiveness=0.80)
    _add_invoice(ml_opt_db, 101, "B-S1", "100000.00")

    monkeypatch.setattr(
        discount_optimizer,
        "_predict_invoice_late_prob",
        lambda db, invoice_id: 0.70,
    )

    res = generate_discount_recommendations(ml_opt_db, company_id=1)
    assert res["model_used"] is True
    assert res["urgency_source"] == "computed"
    assert res["is_urgent"] is False
    assert len(res["recommendations"]) == 1

    rec = res["recommendations"][0]
    assert rec["offered_rate_pct"] == Decimal("0.010")
    assert rec["expected_benefit"] == Decimal("2100.00")
    assert rec["discount_cost"] == Decimal("1000.00")
    assert rec["p_accept"] == Decimal("0.8000")
    assert rec["ebv"] == Decimal("880.00")
    assert rec["delay_cost_factor_used"] == Decimal("0.03")
    assert rec["p_late"] == pytest.approx(0.70)
    assert rec["on_time_probability"] == pytest.approx(0.30)
    assert any("P(late)=0.70" in r for r in rec["reasons"])


def test_s2_and_s3_on_time_filter_healthy_vs_urgent(ml_opt_db, monkeypatch):
    """S2: P(late)=0.05 (on_time=0.95 >= 0.90) & HEALTHY -> filtered out.
    S3: Same invoice under URGENT -> bypasses on-time filter (and is recommended when EBV > 0).
    """
    _add_buyer(ml_opt_db, "B-S2", tier="A", responsiveness=0.90)
    _add_invoice(ml_opt_db, 201, "B-S2", "100000.00")

    monkeypatch.setattr(
        discount_optimizer,
        "_predict_invoice_late_prob",
        lambda db, invoice_id: 0.05,
    )

    # S2: HEALTHY (no forecast -> urgency_source="none")
    res_healthy = generate_discount_recommendations(ml_opt_db, company_id=1)
    assert res_healthy["recommendations"] == []
    excl = {e["invoice_id"]: e["reasons"] for e in res_healthy["excluded_invoices"]}
    assert "on_time_probability_gte_90" in excl[201]

    # S3: URGENT forecast -> on-time filter bypassed.
    # With default delay_cost_factor=0.03, EBV = p_accept*(150 - 500) < 0 so skipped as non_positive_ebv
    # (NOT filtered by on_time_probability_gte_90).
    ml_opt_db.add(
        Forecast(
            company_id=1,
            forecast_date=BUSINESS_DATE,
            horizon_days=30,
            net_liquidity=Decimal("-50000.00"),
            status="URGENT",
        )
    )
    ml_opt_db.commit()

    res_urgent = generate_discount_recommendations(ml_opt_db, company_id=1)
    assert res_urgent["is_urgent"] is True
    assert res_urgent["urgency_source"] == "persisted"
    excl_urgent = {e["invoice_id"]: e["reasons"] for e in res_urgent["excluded_invoices"]}
    assert "on_time_probability_gte_90" not in excl_urgent.get(201, [])
    assert "non_positive_ebv" in excl_urgent[201]


def test_s4_one_offer_per_buyer_keeps_higher_ebv(ml_opt_db, monkeypatch):
    """S4: Two invoices for same buyer -> only one offer (higher EBV).

    Invoice 301: 100,000, P(late)=0.60, Tier B (cap 1.0%), resp=0.80:
      Benefit = 100,000 * 0.60 * 0.03 = 1,800
      rate=0.010: Cost=1,000, p_accept=0.80 -> EBV = 0.80*(1800-1000) = 640.00
    Invoice 302: 200,000, P(late)=0.60, Tier B (cap 1.0%), resp=0.80:
      Benefit = 200,000 * 0.60 * 0.03 = 3,600
      rate=0.010: Cost=2,000, p_accept=0.80 -> EBV = 0.80*(3600-2000) = 1280.00 <-- WINNER
    """
    _add_buyer(ml_opt_db, "B-S4", tier="B", responsiveness=0.80)
    _add_invoice(ml_opt_db, 301, "B-S4", "100000.00", days_to_due=12)
    _add_invoice(ml_opt_db, 302, "B-S4", "200000.00", days_to_due=20)

    monkeypatch.setattr(
        discount_optimizer,
        "_predict_invoice_late_prob",
        lambda db, invoice_id: 0.60,
    )

    res = generate_discount_recommendations(ml_opt_db, company_id=1)
    assert [r["invoice_id"] for r in res["recommendations"]] == [302]
    assert res["recommendations"][0]["ebv"] == Decimal("1280.00")
    excl = {e["invoice_id"]: e["reasons"] for e in res["excluded_invoices"]}
    assert "one_offer_per_buyer_per_run" in excl[301]


def test_tier_cap_never_exceeded_budget_respected_and_fallback(ml_opt_db, monkeypatch):
    """Tier cap enforced, total <= budget, and model unavailable falls back cleanly."""
    _add_buyer(ml_opt_db, "B-CAP", tier="B", responsiveness=1.0)
    _add_invoice(ml_opt_db, 401, "B-CAP", "100000.00")

    # Even with P(late)=0.99, Tier B cannot exceed 1.0% (0.010)
    monkeypatch.setattr(
        discount_optimizer,
        "_predict_invoice_late_prob",
        lambda db, invoice_id: 0.99,
    )
    res = generate_discount_recommendations(ml_opt_db, company_id=1)
    assert res["recommendations"][0]["offered_rate_pct"] <= Decimal("0.010")
    assert res["new_recommendation_total"] <= res["weekly_budget"]

    # Model unavailable -> fallback with model_used=False
    monkeypatch.setattr(
        discount_optimizer,
        "_predict_invoice_late_prob",
        lambda db, invoice_id: None,
    )
    res_fb = generate_discount_recommendations(ml_opt_db, company_id=1)
    assert res_fb["model_used"] is False
    assert len(res_fb["recommendations"]) == 1
    assert res_fb["recommendations"][0]["offered_rate_pct"] == Decimal("0.010")
