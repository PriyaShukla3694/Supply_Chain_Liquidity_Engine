from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.business_rules import set_business_rule
from app.core.config import settings
from app.core.security import create_access_token, get_password_hash
from app.db.session import Base, get_db
from app.main import app
from app.models.audit_log import AuditLog
from app.models.buyer import Buyer
from app.models.cash_flow import CashFlow
from app.models.company import Company
from app.models.forecast import Forecast
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.models.user import User
from app.services import discount_optimizer
from app.services.discount_optimizer import generate_discount_recommendations

AS_OF = date(2025, 3, 17)


@pytest.fixture
def opt_fc_setup(monkeypatch):
    monkeypatch.setattr(settings, "REFERENCE_DATE", AS_OF)
    monkeypatch.setattr(discount_optimizer, "_predict_invoice_late_prob", lambda db, inv_id: 0.70)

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

    hashed = get_password_hash("Secret123!")
    admin = User(id=1, username="admin1", email="a1@c1.com", hashed_password=hashed, role="admin", company_id=1, is_active=True)
    finance = User(id=2, username="finance1", email="f1@c1.com", hashed_password=hashed, role="finance_manager", company_id=1, is_active=True)
    analyst = User(id=3, username="analyst1", email="an1@c1.com", hashed_password=hashed, role="analyst", company_id=1, is_active=True)
    db.add_all([admin, finance, analyst])
    db.commit()

    db.add(Supplier(supplier_id="SUP-1", name="Supplier 1", company_id=1, is_active=True))
    db.commit()

    db.add_all([
        Buyer(buyer_id="B-C", country_code="IN", primary_supplier_id="SUP-1", credit_limit=Decimal("1000000.00"), tier="C", discount_responsiveness=Decimal("0.80")),
        Buyer(buyer_id="B-A-ONTIME", country_code="IN", primary_supplier_id="SUP-1", credit_limit=Decimal("1000000.00"), tier="A", discount_responsiveness=Decimal("0.80")),
    ])
    db.commit()

    db.add_all([
        Invoice(invoice_id=101, supplier_id="SUP-1", buyer_id="B-C", invoice_amount=Decimal("100000.00"), invoice_date=AS_OF - timedelta(days=5), due_date=AS_OF + timedelta(days=20), invoice_status="open"),
        Invoice(invoice_id=102, supplier_id="SUP-1", buyer_id="B-A-ONTIME", invoice_amount=Decimal("100000.00"), invoice_date=AS_OF - timedelta(days=5), due_date=AS_OF + timedelta(days=20), invoice_status="open"),
    ])
    db.commit()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    def _hdr(u: User):
        tok = create_access_token(data={"sub": u.username, "role": u.role, "company_id": u.company_id})
        return {"Authorization": f"Bearer {tok}"}

    yield {
        "client": client,
        "db": db,
        "admin_headers": _hdr(admin),
        "finance_headers": _hdr(finance),
        "analyst_headers": _hdr(analyst),
    }

    app.dependency_overrides.clear()
    db.close()


def test_tier_c_and_ontime_bypass_only_when_urgent(opt_fc_setup, monkeypatch):
    """Hand arithmetic for Tier C invoice 101 (100,000, P(late)=0.70, resp=0.80):
      Benefit = 100,000 * 0.70 * 0.03 = 2,100.00
      rate=0.005: p_accept=0.40, Cost=500  -> EBV = 0.40 * (2100 - 500)  = 640.00
      rate=0.010: p_accept=0.80, Cost=1000 -> EBV = 0.80 * (2100 - 1000) = 880.00 <-- MAX (Tier C urgent cap 1.0%)
    """
    s = opt_fc_setup
    db = s["db"]

    # Invoice 101 has P(late)=0.70 (Tier C); invoice 102 has P(late)=0.05 (on-time 95%)
    monkeypatch.setattr(
        discount_optimizer,
        "_predict_invoice_late_prob",
        lambda _db, inv_id: 0.70 if inv_id == 101 else 0.05,
    )

    for status_val in ("HEALTHY", "WATCH"):
        db.query(Forecast).delete()
        db.add(Forecast(company_id=1, forecast_date=AS_OF, horizon_days=30, net_liquidity=Decimal("-100.00") if status_val == "WATCH" else Decimal("100.00"), status=status_val))
        db.commit()
        res = generate_discount_recommendations(db, company_id=1)
        assert res["is_urgent"] is False
        assert res["urgency_source"] == "persisted"
        assert res["recommendations"] == []

    # Persisted URGENT -> Tier C eligible up to 1.0% (EBV=880.00) and on-time filter bypassed (102 still skipped only if EBV<=0)
    db.query(Forecast).delete()
    db.add(Forecast(company_id=1, forecast_date=AS_OF, horizon_days=7, net_liquidity=Decimal("-5000.00"), status="URGENT"))
    db.commit()
    res_urg = generate_discount_recommendations(db, company_id=1)
    assert res_urg["is_urgent"] is True
    assert res_urg["urgency_source"] == "persisted"
    assert [r["invoice_id"] for r in res_urg["recommendations"]] == [101]
    assert res_urg["recommendations"][0]["offered_rate_pct"] == Decimal("0.010")
    assert res_urg["recommendations"][0]["ebv"] == Decimal("880.00")
    excl_urg = {e["invoice_id"]: e["reasons"] for e in res_urg["excluded_invoices"]}
    assert "on_time_probability_gte_90" not in excl_urg.get(102, [])


def test_urgency_resolution_all_four_sources(opt_fc_setup, monkeypatch):
    s = opt_fc_setup
    db = s["db"]

    # 1. 'computed' when no persisted Forecast and no override
    res_comp = generate_discount_recommendations(db, company_id=1)
    assert res_comp["urgency_source"] == "computed"
    assert res_comp["override_active"] is False
    assert res_comp["liquidity"]["urgency_source"] == "computed"

    # 2. 'none' when generate_cash_forecast raises
    monkeypatch.setattr(discount_optimizer, "generate_cash_forecast", lambda **kw: (_ for _ in ()).throw(RuntimeError("boom")))
    res_none = generate_discount_recommendations(db, company_id=1)
    assert res_none["urgency_source"] == "none"
    assert res_none["is_urgent"] is False

    # 3. 'persisted' when Forecast row exists
    db.add(Forecast(company_id=1, forecast_date=AS_OF, horizon_days=30, net_liquidity=Decimal("1000.00"), status="HEALTHY"))
    db.commit()
    res_pers = generate_discount_recommendations(db, company_id=1)
    assert res_pers["urgency_source"] == "persisted"

    # 4. 'override' beats persisted
    set_business_rule(db, "forecast.urgency_override", "URGENT", updated_by="admin1")
    res_ovr = generate_discount_recommendations(db, company_id=1)
    assert res_ovr["urgency_source"] == "override"
    assert res_ovr["override_active"] is True
    assert res_ovr["is_urgent"] is True
    assert res_ovr["liquidity"]["status"] == "URGENT"
    assert res_ovr["liquidity"]["override_active"] is True


def test_override_rbac_audit_and_response_shape(opt_fc_setup):
    s = opt_fc_setup
    c = s["client"]

    # RBAC: 401 unauthenticated, 403 analyst & finance_manager, 200 admin
    assert c.put("/forecast/override", json={"urgency_override": "URGENT", "reason": "test"}).status_code == 401
    assert c.put("/forecast/override", json={"urgency_override": "URGENT", "reason": "test"}, headers=s["analyst_headers"]).status_code == 403
    assert c.put("/forecast/override", json={"urgency_override": "URGENT", "reason": "test"}, headers=s["finance_headers"]).status_code == 403

    r_ok = c.put("/forecast/override", json={"urgency_override": "URGENT", "reason": "Cash crunch drill"}, headers=s["admin_headers"])
    assert r_ok.status_code == 200
    assert r_ok.json()["override_active"] is True

    # AuditLog written
    audits = s["db"].query(AuditLog).filter(AuditLog.action == "FORECAST_URGENCY_OVERRIDE").all()
    assert len(audits) == 1
    assert audits[0].payload["old_value"] is None
    assert audits[0].payload["new_value"] == "URGENT"
    assert audits[0].payload["reason"] == "Cash crunch drill"

    # GET /forecast and GET /discounts/recommendations show override_active=True, forecast_status, effective_status, override_reason
    r_fc = c.get("/forecast", headers=s["analyst_headers"])
    assert r_fc.status_code == 200
    fc_body = r_fc.json()
    assert fc_body["override_active"] is True
    assert fc_body["override_reason"] == "Cash crunch drill"
    assert fc_body["forecast_status"] in ("HEALTHY", "WATCH", "URGENT")
    assert fc_body["effective_status"] == "URGENT"
    assert fc_body["urgency_source"] == "override"

    r_disc = c.get("/discounts/recommendations", headers=s["admin_headers"])
    assert r_disc.status_code == 200
    body = r_disc.json()
    assert body["override_active"] is True
    assert body["urgency_source"] == "override"
    assert body["is_urgent"] is True
    assert body["liquidity"]["status"] == "URGENT"
    assert body["liquidity"]["effective_status"] == "URGENT"
    assert body["liquidity"]["forecast_status"] == fc_body["forecast_status"]
    assert body["liquidity"]["override_reason"] == "Cash crunch drill"
    assert "weekly_budget" in body and "recommendations" in body and "excluded_invoices" in body
