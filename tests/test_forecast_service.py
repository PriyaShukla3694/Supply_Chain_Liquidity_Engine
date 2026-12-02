from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.business_rules import set_business_rule
from app.core.config import settings
from app.db.session import Base
from app.models.buyer import Buyer
from app.models.cash_flow import CashFlow
from app.models.company import Company
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.services import forecast_service
from app.services.buyer_scoring import get_business_as_of_date
from app.services.forecast_service import generate_cash_forecast

AS_OF = date(2025, 3, 15)


@pytest.fixture
def fc_db(monkeypatch):
    monkeypatch.setattr(settings, "REFERENCE_DATE", AS_OF)
    monkeypatch.setattr(settings, "BUSINESS_AS_OF_DATE", AS_OF)

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()

    db.add_all([
        Company(id=1, name="Acme Supply", industry="Manufacturing"),
        Company(id=2, name="Beta Retail", industry="Retail"),
    ])
    db.commit()

    db.add_all([
        Supplier(supplier_id="SUP-1", name="Supplier 1", company_id=1, is_active=True),
        Supplier(supplier_id="SUP-2", name="Supplier 2", company_id=2, is_active=True),
    ])
    db.commit()

    db.add_all([
        Buyer(buyer_id="BUY-1", country_code="IN", primary_supplier_id="SUP-1", credit_limit=Decimal("1000000.00"), tier="A"),
        Buyer(buyer_id="BUY-2", country_code="IN", primary_supplier_id="SUP-2", credit_limit=Decimal("1000000.00"), tier="A"),
    ])
    db.commit()

    yield db
    db.close()


def _seed_cf(db, company_id: int, daily_outflow: str, opening: str = "50000.00", min_buffer: str = "40000.00"):
    db.add(
        CashFlow(
            company_id=company_id,
            date=AS_OF,
            inflow_actual=Decimal("0.00"),
            outflow_actual=Decimal(daily_outflow),
            net_cash_flow=-Decimal(daily_outflow),
            opening_balance=Decimal(opening) + Decimal(daily_outflow),
            closing_balance=Decimal(opening),
            outstanding_receivables=Decimal("0.00"),
            min_cash_buffer=Decimal(min_buffer),
            liquidity_gap=Decimal("0.00"),
        )
    )
    db.commit()


def _seed_settled_late(db, invoice_id: int, days_late: int, is_late: bool = True, supplier_id: str = "SUP-1", buyer_id: str = "BUY-1"):
    inv_date = AS_OF - timedelta(days=45)
    due = inv_date + timedelta(days=30)
    settled = due + timedelta(days=days_late)
    db.add(
        Invoice(
            invoice_id=invoice_id,
            supplier_id=supplier_id,
            buyer_id=buyer_id,
            invoice_amount=Decimal("10000.00"),
            invoice_date=inv_date,
            due_date=due,
            invoice_status="settled",
            settled_date=settled,
            days_late=days_late,
            is_late=is_late,
        )
    )
    db.commit()


def _seed_open(db, invoice_id: int, amount: str, due_offset_days: int, supplier_id: str = "SUP-1", buyer_id: str = "BUY-1"):
    db.add(
        Invoice(
            invoice_id=invoice_id,
            supplier_id=supplier_id,
            buyer_id=buyer_id,
            invoice_amount=Decimal(amount),
            invoice_date=AS_OF - timedelta(days=10),
            due_date=AS_OF + timedelta(days=due_offset_days),
            invoice_status="open",
            settled_date=None,
        )
    )
    db.commit()


def test_scenario_urgent(fc_db, monkeypatch):
    """URGENT arithmetic (include_pipeline=False):
      daily_outflow = 2,000 -> 7d outflow = 14,000; 30d outflow = 60,000.
      Open invoice 80,000 due at day 10 (outside 7d window), P(late)=0.50, avg_late_days=10:
        day 10 inflow = 40,000; day 20 inflow = 40,000.
      net_7d  = 0 - 14,000 = -14,000 < 0 -> URGENT.
      net_30d = 80,000 - 60,000 = +20,000.
      buffer_gap = 50,000 - 40,000 = +10,000 (informational only).
    """
    set_business_rule(fc_db, "forecast", {"opening_balance": 0.0, "include_pipeline": False})
    _seed_cf(fc_db, 1, daily_outflow="2000.00", opening="50000.00", min_buffer="40000.00")
    _seed_settled_late(fc_db, 1, days_late=10, is_late=True)
    _seed_open(fc_db, 101, amount="80000.00", due_offset_days=10)

    monkeypatch.setattr(forecast_service, "_predict_invoice_late_prob", lambda db, inv_id: 0.50)

    res = generate_cash_forecast(fc_db, company_id=1, as_of=AS_OF)
    assert res["status"] == "URGENT"
    assert res["net_7d"] == Decimal("-14000.00")
    assert res["net_30d"] == Decimal("20000.00")
    assert res["buffer_gap"] == Decimal("10000.00")
    assert res["avg_late_days"] == 10
    assert res["model_used"] is True
    assert len(res["series"]) == 30


def test_scenario_watch(fc_db, monkeypatch):
    """WATCH arithmetic:
      daily_outflow = 2,000 -> 7d outflow = 14,000; 30d outflow = 60,000.
      Open invoice 20,000 due at day 5, P(late)=0.0 -> 20,000 inflow at day 5.
      net_7d  = 20,000 - 14,000 = +6,000 >= 0.
      net_30d = 20,000 - 60,000 = -40,000 < 0 -> WATCH.
    """
    _seed_cf(fc_db, 1, daily_outflow="2000.00")
    _seed_open(fc_db, 201, amount="20000.00", due_offset_days=5)

    monkeypatch.setattr(forecast_service, "_predict_invoice_late_prob", lambda db, inv_id: 0.0)

    res = generate_cash_forecast(fc_db, company_id=1, as_of=AS_OF)
    assert res["status"] == "WATCH"
    assert res["net_7d"] == Decimal("6000.00")
    assert res["net_30d"] == Decimal("-40000.00")


def test_scenario_healthy(fc_db, monkeypatch):
    """HEALTHY arithmetic:
      daily_outflow = 2,000 -> 7d outflow = 14,000; 30d outflow = 60,000.
      Open invoice 20,000 at day 5 + 50,000 at day 15, P(late)=0.0 -> 70,000 total inflow.
      net_7d  = 20,000 - 14,000 = +6,000 >= 0.
      net_30d = 70,000 - 60,000 = +10,000 >= 0 -> HEALTHY.
    """
    _seed_cf(fc_db, 1, daily_outflow="2000.00")
    _seed_open(fc_db, 301, amount="20000.00", due_offset_days=5)
    _seed_open(fc_db, 302, amount="50000.00", due_offset_days=15)

    monkeypatch.setattr(forecast_service, "_predict_invoice_late_prob", lambda db, inv_id: 0.0)

    res = generate_cash_forecast(fc_db, company_id=1, as_of=AS_OF)
    assert res["status"] == "HEALTHY"
    assert res["net_7d"] == Decimal("6000.00")
    assert res["net_30d"] == Decimal("10000.00")


def test_overdue_invoice_placed_at_as_of_plus_avg_late_days(fc_db, monkeypatch):
    _seed_cf(fc_db, 1, daily_outflow="1000.00")
    _seed_settled_late(fc_db, 1, days_late=10, is_late=True)
    # Overdue by 5 days (due_offset_days = -5)
    _seed_open(fc_db, 401, amount="30000.00", due_offset_days=-5)

    monkeypatch.setattr(forecast_service, "_predict_invoice_late_prob", lambda db, inv_id: 0.60)

    res = generate_cash_forecast(fc_db, company_id=1, as_of=AS_OF)
    # Overdue by 5 days with avg_late_days=10 -> due_date + 10d = as_of + 5d (index 4), not dumped on day 1
    assert res["series"][0]["expected_inflow"] == Decimal("0.00")
    assert res["series"][4]["expected_inflow"] == Decimal("30000.00")


def test_business_date_company_isolation_and_model_fallback(fc_db, monkeypatch):
    set_business_rule(fc_db, "forecast", {"opening_balance": 0.0, "include_pipeline": False})
    _seed_cf(fc_db, 1, daily_outflow="1000.00", opening="10000.00")
    _seed_cf(fc_db, 2, daily_outflow="9000.00", opening="999999.00")

    # Settled history for company 1: 1 late (10d) + 1 on-time (0d) -> hist_late_rate = 0.50
    _seed_settled_late(fc_db, 1, days_late=10, is_late=True)
    _seed_settled_late(fc_db, 2, days_late=0, is_late=False)

    _seed_open(fc_db, 501, amount="40000.00", due_offset_days=5)
    # Company 2 open invoice must be isolated
    _seed_open(fc_db, 601, amount="500000.00", due_offset_days=5, supplier_id="SUP-2", buyer_id="BUY-2")

    # Force model unavailable -> fallback to hist_late_rate=0.50
    monkeypatch.setattr(forecast_service, "_predict_invoice_late_prob", lambda db, inv_id: None)

    expected_as_of = get_business_as_of_date(fc_db)
    res = generate_cash_forecast(fc_db, company_id=1, as_of=None)
    assert res["as_of"] == expected_as_of
    assert res["as_of"] != date.today()
    assert res["model_used"] is False
    # Latest CashFlow <= expected_as_of (2025-03-10): none since _seed_cf is at 2025-03-15,
    # so fallback opening_balance (0.00) is used; pass as_of=AS_OF to test CashFlow opening balance.
    res_with_cf = generate_cash_forecast(fc_db, company_id=1, as_of=AS_OF)
    assert res_with_cf["opening_balance"] == Decimal("10000.00")
    assert res_with_cf["model_used"] is False
    # Day 5 gets 40,000 * 0.50 = 20,000; Day 15 (5 + 10) gets 40,000 * 0.50 = 20,000
    assert res_with_cf["series"][4]["expected_inflow"] == Decimal("20000.00")
    assert res_with_cf["series"][14]["expected_inflow"] == Decimal("20000.00")


def test_survival_conditioning_and_pipeline_toggle(fc_db, monkeypatch):
    """Test empirical survival conditioning (early/late offsets) and pipeline inflow toggle."""
    _seed_cf(fc_db, 1, daily_outflow="1000.00", opening="20000.00")
    # Seed 2 settled on-time invoices: one paid 10d early (-10), one paid on due_date (0) -> 50%/50%
    _seed_settled_late(fc_db, 1, days_late=-10, is_late=False)
    _seed_settled_late(fc_db, 2, days_late=0, is_late=False)

    # Open invoice 50,000 due at AS_OF + 5d:
    # - offset -10 -> AS_OF - 5d (<= AS_OF, does NOT survive!)
    # - offset   0 -> AS_OF + 5d (> AS_OF, survives -> 100% renormalized to day 5!)
    _seed_open(fc_db, 701, amount="50000.00", due_offset_days=5)
    monkeypatch.setattr(forecast_service, "_predict_invoice_late_prob", lambda db, inv_id: 0.0)

    set_business_rule(fc_db, "forecast", {"opening_balance": 0.0, "include_pipeline": False})
    res_no_pipe = generate_cash_forecast(fc_db, company_id=1, as_of=AS_OF)
    assert res_no_pipe["include_pipeline"] is False
    assert res_no_pipe["series"][4]["open_invoice_inflow"] == Decimal("50000.00")
    assert res_no_pipe["series"][4]["pipeline_inflow"] == Decimal("0.00")

    set_business_rule(fc_db, "forecast", {"opening_balance": 0.0, "include_pipeline": True})
    res_pipe = generate_cash_forecast(fc_db, company_id=1, as_of=AS_OF)
    assert res_pipe["include_pipeline"] is True
    assert any(d["pipeline_inflow"] > Decimal("0.00") for d in res_pipe["series"])
    assert any("pipeline (not yet issued)" in a for a in res_pipe["assumptions"])
