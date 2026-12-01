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
from app.models.discount_offer import DiscountOffer
from app.models.forecast import Forecast
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.services import discount_optimizer
from app.services.discount_optimizer import (
    _get_tier_cap,
    generate_discount_recommendations,
)

BUSINESS_DATE = date(2025, 3, 17)  # Monday


@pytest.fixture
def opt_db(monkeypatch):
    monkeypatch.setattr(settings, "REFERENCE_DATE", BUSINESS_DATE)

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()

    c1 = Company(id=1, name="Acme Supply", industry="Manufacturing")
    db.add(c1)
    db.commit()

    s1 = Supplier(supplier_id="SUP-1", name="Supplier 1", company_id=1, is_active=True)
    db.add(s1)
    db.commit()

    yield db
    db.close()


def _add_buyer(db, buyer_id: str, tier: str = "A", blacklisted: bool = False, disputed_flag: bool = False, responsiveness: float = 0.5):
    b = Buyer(
        buyer_id=buyer_id,
        country_code="IN",
        primary_supplier_id="SUP-1",
        credit_limit=Decimal("5000000.00"),
        tier=tier,
        blacklisted=blacklisted,
        disputed_flag=disputed_flag,
        discount_responsiveness=Decimal(str(responsiveness)),
    )
    db.add(b)
    db.commit()
    return b


def _add_invoice(db, invoice_id: int, buyer_id: str, amount: str, days_to_due: int, status: str = "open", disputed: bool = False):
    inv = Invoice(
        invoice_id=invoice_id,
        supplier_id="SUP-1",
        buyer_id=buyer_id,
        invoice_amount=Decimal(amount),
        invoice_date=BUSINESS_DATE - timedelta(days=5),
        due_date=BUSINESS_DATE + timedelta(days=days_to_due),
        invoice_status=status,
        disputed=disputed,
    )
    db.add(inv)
    db.commit()
    return inv


def test_eligibility_exclusions_and_tier_c_urgency(opt_db):
    _add_buyer(opt_db, "B-A", tier="A")
    _add_buyer(opt_db, "B-C", tier="C")
    _add_buyer(opt_db, "B-BLACK", tier="A", blacklisted=True)
    _add_buyer(opt_db, "B-DISP", tier="A", disputed_flag=True)

    # Eligible control
    _add_invoice(opt_db, 1, "B-A", "100000.00", days_to_due=10)
    # Not open (settled) -> filtered out before recommendations
    _add_invoice(opt_db, 2, "B-A", "100000.00", days_to_due=20, status="settled")
    # Overdue (open, due_date < business_date -> days_until_due = -2)
    _add_invoice(opt_db, 3, "B-A", "100000.00", days_to_due=-2)
    # days_until_due < 10
    _add_invoice(opt_db, 4, "B-A", "100000.00", days_to_due=9)
    # Disputed invoice
    _add_invoice(opt_db, 5, "B-A", "100000.00", days_to_due=15, disputed=True)
    # Disputed buyer flag
    _add_invoice(opt_db, 6, "B-DISP", "100000.00", days_to_due=15)
    # Amount < 50,000
    _add_invoice(opt_db, 7, "B-A", "49999.99", days_to_due=15)
    # Tier C (non-urgent)
    _add_invoice(opt_db, 8, "B-C", "100000.00", days_to_due=15)
    # Blacklisted buyer
    _add_invoice(opt_db, 9, "B-BLACK", "100000.00", days_to_due=15)

    res = generate_discount_recommendations(opt_db, company_id=1)
    assert [r["invoice_id"] for r in res["recommendations"]] == [1]

    excluded_map = {e["invoice_id"]: e["reasons"] for e in res["excluded_invoices"]}
    assert 2 not in excluded_map and 2 not in [r["invoice_id"] for r in res["recommendations"]]
    assert "days_until_due_less_than_10" in excluded_map[3]
    assert "days_until_due_less_than_10" in excluded_map[4]
    assert "invoice_disputed" in excluded_map[5]
    assert "invoice_disputed" in excluded_map[6]
    assert "amount_below_minimum_threshold" in excluded_map[7]
    assert "tier_c_ineligible_without_urgency" in excluded_map[8]
    assert "buyer_blacklisted" in excluded_map[9]

    # Now add URGENT forecast -> Tier C becomes eligible
    opt_db.add(
        Forecast(
            company_id=1,
            forecast_date=BUSINESS_DATE,
            horizon_days=30,
            net_liquidity=Decimal("-50000.00"),
            status="URGENT",
        )
    )
    opt_db.commit()

    res_urgent = generate_discount_recommendations(opt_db, company_id=1)
    assert res_urgent["is_urgent"] is True
    rec_ids = {r["invoice_id"] for r in res_urgent["recommendations"]}
    assert rec_ids == {1, 8}


def test_tier_caps_and_half_percent_grid(opt_db, monkeypatch):
    """Hand arithmetic (P(late)=0.90, resp=0.50, delay_cost_factor=0.03, p_accept_scale=0.01):
      Benefit = 100,000 * 0.90 * 0.03 = 2,700
      r=0.005: p_accept=0.25, Cost=500  -> EBV = 0.25*(2700-500)  = 550.00
      r=0.010: p_accept=0.50, Cost=1000 -> EBV = 0.50*(2700-1000) = 850.00 (Tier B/C-urgent max)
      r=0.015: p_accept=0.75, Cost=1500 -> EBV = 0.75*(2700-1500) = 900.00 (Tier A max)
    """
    monkeypatch.setattr(
        discount_optimizer,
        "_predict_invoice_late_prob",
        lambda db, invoice_id: 0.90,
    )

    _add_buyer(opt_db, "B-A", tier="A")
    _add_buyer(opt_db, "B-B", tier="B")
    _add_buyer(opt_db, "B-C", tier="C")

    _add_invoice(opt_db, 10, "B-A", "100000.00", days_to_due=15)
    _add_invoice(opt_db, 11, "B-B", "100000.00", days_to_due=16)
    _add_invoice(opt_db, 12, "B-C", "100000.00", days_to_due=17)

    # Non-urgent C cap helper is 0.5%
    assert _get_tier_cap("C", urgent=False, tier_rules={}) == Decimal("0.005")

    res = generate_discount_recommendations(opt_db, company_id=1)
    rates = {r["buyer_tier"]: r["offered_rate_pct"] for r in res["recommendations"]}
    assert rates["A"] <= Decimal("0.015")
    assert rates["B"] <= Decimal("0.010")
    assert rates["A"] == Decimal("0.015")
    assert rates["B"] == Decimal("0.010")
    assert "C" not in rates
    for r in res["recommendations"]:
        assert r["offered_rate_pct"] % Decimal("0.005") == Decimal("0")

    # Urgent -> C up to 1.0%
    opt_db.add(
        Forecast(
            company_id=1,
            forecast_date=BUSINESS_DATE,
            horizon_days=30,
            net_liquidity=Decimal("-10000.00"),
            status="URGENT",
        )
    )
    opt_db.commit()

    res_urgent = generate_discount_recommendations(opt_db, company_id=1)
    for r in res_urgent["recommendations"]:
        assert r["offered_rate_pct"] % Decimal("0.005") == Decimal("0")
    rates_urgent = {r["buyer_tier"]: r["offered_rate_pct"] for r in res_urgent["recommendations"]}
    assert rates_urgent["C"] <= Decimal("0.010")
    assert rates_urgent["C"] == Decimal("0.010")


def test_weekly_budget_clamp_and_existing_allocation(opt_db, monkeypatch):
    """Hand arithmetic (P(late)=0.90, resp=0.50, Tier A):
      Optimal rate = 1.5%; 100,000 * 1.5% = 1,500 discount.
      Small eligible total (100,000): 1.5% = 1,500 -> clamped to min 30,000.
      With existing allocation 29,000 (rejected 5,000 ignored): remaining = 1,000 < 1,500 -> inv 21 excluded.
      Large eligible total (>= 10,000,000): 1.5% >= 150,000 -> clamped to max 100,000.
    """
    monkeypatch.setattr(
        discount_optimizer,
        "_predict_invoice_late_prob",
        lambda db, invoice_id: 0.90,
    )

    _add_buyer(opt_db, "B-A", tier="A")

    # Small eligible value (100,000 -> 1.5% = 1,500 -> clamped to min 30,000)
    _add_invoice(opt_db, 20, "B-A", "100000.00", days_to_due=15)
    res_min = generate_discount_recommendations(opt_db, company_id=1)
    assert res_min["weekly_budget"] == Decimal("30000.00")

    # Existing allocation this week subtracts from remaining budget
    opt_db.add(
        DiscountOffer(
            offer_id="OFF-EXIST-1",
            invoice_id=20,
            buyer_id="B-A",
            offer_date=BUSINESS_DATE,
            deadline_date=BUSINESS_DATE + timedelta(days=5),
            invoice_amount=Decimal("100000.00"),
            offered_rate_pct=Decimal("0.015"),
            discount_amount=Decimal("29000.00"),
            net_payable_if_accepted=Decimal("71000.00"),
            days_accelerated=0,
            status="offered",
            recommended_by="optimizer",
            requires_approval=True,
        )
    )
    # Rejected offer in same week should NOT count toward allocation
    opt_db.add(
        DiscountOffer(
            offer_id="OFF-REJ-1",
            invoice_id=20,
            buyer_id="B-A",
            offer_date=BUSINESS_DATE,
            deadline_date=BUSINESS_DATE + timedelta(days=5),
            invoice_amount=Decimal("100000.00"),
            offered_rate_pct=Decimal("0.015"),
            discount_amount=Decimal("5000.00"),
            net_payable_if_accepted=Decimal("95000.00"),
            days_accelerated=0,
            status="rejected",
            recommended_by="optimizer",
            requires_approval=True,
        )
    )
    opt_db.commit()

    # Add another buyer without cooldown so budget check runs
    _add_buyer(opt_db, "B-A2", tier="A")
    # 100,000 * 1.5% = 1,500 > remaining 1,000 -> excluded for budget
    _add_invoice(opt_db, 21, "B-A2", "100000.00", days_to_due=12)

    res_alloc = generate_discount_recommendations(opt_db, company_id=1)
    assert res_alloc["existing_allocation"] == Decimal("29000.00")
    assert res_alloc["new_recommendation_total"] <= res_alloc["weekly_budget"] - res_alloc["existing_allocation"]
    excl = {e["invoice_id"]: e["reasons"] for e in res_alloc["excluded_invoices"]}
    assert "weekly_budget_exhausted" in excl[21]

    # Large eligible value (>= 10,000,000 -> 1.5% = 150,000 -> clamped to max 100,000)
    _add_buyer(opt_db, "B-A3", tier="A")
    _add_invoice(opt_db, 22, "B-A3", "10000000.00", days_to_due=20)
    res_max = generate_discount_recommendations(opt_db, company_id=1)
    assert res_max["weekly_budget"] == Decimal("100000.00")


def test_buyer_cooldown_14_days(opt_db):
    _add_buyer(opt_db, "B-COOL", tier="A")
    _add_buyer(opt_db, "B-REJ", tier="A")
    _add_buyer(opt_db, "B-OLD", tier="A")

    _add_invoice(opt_db, 30, "B-COOL", "100000.00", days_to_due=15)
    _add_invoice(opt_db, 31, "B-REJ", "100000.00", days_to_due=15)
    _add_invoice(opt_db, 32, "B-OLD", "100000.00", days_to_due=15)

    # Non-rejected offer 14 days ago -> still in cooldown
    opt_db.add(
        DiscountOffer(
            offer_id="OFF-COOL",
            invoice_id=30,
            buyer_id="B-COOL",
            offer_date=BUSINESS_DATE - timedelta(days=14),
            deadline_date=BUSINESS_DATE,
            invoice_amount=Decimal("100000.00"),
            offered_rate_pct=Decimal("0.015"),
            discount_amount=Decimal("1500.00"),
            net_payable_if_accepted=Decimal("98500.00"),
            days_accelerated=0,
            status="accepted",
            recommended_by="optimizer",
            requires_approval=True,
        )
    )
    # Rejected offer 3 days ago -> NOT in cooldown
    opt_db.add(
        DiscountOffer(
            offer_id="OFF-REJ",
            invoice_id=31,
            buyer_id="B-REJ",
            offer_date=BUSINESS_DATE - timedelta(days=3),
            deadline_date=BUSINESS_DATE + timedelta(days=4),
            invoice_amount=Decimal("100000.00"),
            offered_rate_pct=Decimal("0.015"),
            discount_amount=Decimal("1500.00"),
            net_payable_if_accepted=Decimal("98500.00"),
            days_accelerated=0,
            status="rejected",
            recommended_by="optimizer",
            requires_approval=True,
        )
    )
    # Accepted offer 15 days ago -> outside 14-day cooldown
    opt_db.add(
        DiscountOffer(
            offer_id="OFF-OLD",
            invoice_id=32,
            buyer_id="B-OLD",
            offer_date=BUSINESS_DATE - timedelta(days=15),
            deadline_date=BUSINESS_DATE - timedelta(days=8),
            invoice_amount=Decimal("100000.00"),
            offered_rate_pct=Decimal("0.015"),
            discount_amount=Decimal("1500.00"),
            net_payable_if_accepted=Decimal("98500.00"),
            days_accelerated=0,
            status="accepted",
            recommended_by="optimizer",
            requires_approval=True,
        )
    )
    opt_db.commit()

    res = generate_discount_recommendations(opt_db, company_id=1)
    rec_ids = {r["invoice_id"] for r in res["recommendations"]}
    assert rec_ids == {31, 32}
    excl = {e["invoice_id"]: e["reasons"] for e in res["excluded_invoices"]}
    assert "buyer_cooldown_active" in excl[30]


def test_human_approval_thresholds_and_business_date(opt_db, monkeypatch):
    """Hand arithmetic (P(late)=0.90, resp=0.50, delay_cost_factor=0.03):
      - Inv 40 (60,000, Tier A): optimal rate=1.5%, discount=900 <= 1,000 & inv <= 100,000 -> requires_approval=False
      - Inv 41 (80,000, Tier A): optimal rate=1.5%, discount=1,200 > 1,000 -> requires_approval=True
      - Inv 42 (120,000, Tier B): optimal rate=1.0%, discount=1,200 > 1,000 & inv > 100,000 -> requires_approval=True
    """
    monkeypatch.setattr(
        discount_optimizer,
        "_predict_invoice_late_prob",
        lambda db, invoice_id: 0.90,
    )

    _add_buyer(opt_db, "B-A1", tier="A")
    _add_buyer(opt_db, "B-A2", tier="A")
    _add_buyer(opt_db, "B-B", tier="B")

    _add_invoice(opt_db, 40, "B-A1", "60000.00", days_to_due=12)
    _add_invoice(opt_db, 41, "B-A2", "80000.00", days_to_due=13)
    _add_invoice(opt_db, 42, "B-B", "120000.00", days_to_due=14)

    res = generate_discount_recommendations(opt_db, company_id=1)
    assert res["business_date"] == BUSINESS_DATE
    assert res["business_date"] != date.today()

    by_id = {r["invoice_id"]: r for r in res["recommendations"]}
    assert by_id[40]["requires_approval"] is False
    assert by_id[40]["days_until_due"] == 12
    assert by_id[41]["requires_approval"] is True
    assert by_id[42]["requires_approval"] is True