from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.security import create_access_token, get_password_hash
from app.db.session import Base, get_db
from app.main import app
from app.models.buyer import Buyer
from app.models.cash_flow import CashFlow
from app.models.company import Company
from app.models.forecast import Forecast
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.forecast import ACCURACY_NOTE
from app.services import forecast_service

AS_OF = date(2025, 3, 15)


@pytest.fixture
def forecast_api_setup(monkeypatch):
    monkeypatch.setattr(settings, "REFERENCE_DATE", AS_OF)
    monkeypatch.setattr(settings, "BUSINESS_AS_OF_DATE", AS_OF)
    monkeypatch.setattr(forecast_service, "_predict_invoice_late_prob", lambda db, inv_id: 0.20)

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

    hashed = get_password_hash("Secret123!")
    admin1 = User(id=1, username="admin1", email="a1@c1.com", hashed_password=hashed, role="admin", company_id=1, is_active=True)
    fin1 = User(id=2, username="finance1", email="f1@c1.com", hashed_password=hashed, role="finance_manager", company_id=1, is_active=True)
    analyst1 = User(id=3, username="analyst1", email="an1@c1.com", hashed_password=hashed, role="analyst", company_id=1, is_active=True)
    admin2 = User(id=4, username="admin2", email="a2@c2.com", hashed_password=hashed, role="admin", company_id=2, is_active=True)
    db.add_all([admin1, fin1, analyst1, admin2])
    db.commit()

    db.add_all([
        Supplier(supplier_id="SUP-1", name="Sup 1", company_id=1, is_active=True),
        Supplier(supplier_id="SUP-2", name="Sup 2", company_id=2, is_active=True),
    ])
    db.commit()

    db.add_all([
        Buyer(buyer_id="BUY-1", country_code="IN", primary_supplier_id="SUP-1", credit_limit=Decimal("1000000.00"), tier="A"),
        Buyer(buyer_id="BUY-2", country_code="IN", primary_supplier_id="SUP-2", credit_limit=Decimal("1000000.00"), tier="A"),
    ])
    db.commit()

    db.add_all([
        CashFlow(
            company_id=1,
            date=AS_OF,
            inflow_actual=Decimal("0.00"),
            outflow_actual=Decimal("1000.00"),
            net_cash_flow=Decimal("-1000.00"),
            opening_balance=Decimal("51000.00"),
            closing_balance=Decimal("50000.00"),
            outstanding_receivables=Decimal("0.00"),
            min_cash_buffer=Decimal("40000.00"),
            liquidity_gap=Decimal("0.00"),
        ),
        CashFlow(
            company_id=2,
            date=AS_OF,
            inflow_actual=Decimal("0.00"),
            outflow_actual=Decimal("5000.00"),
            net_cash_flow=Decimal("-5000.00"),
            opening_balance=Decimal("205000.00"),
            closing_balance=Decimal("200000.00"),
            outstanding_receivables=Decimal("0.00"),
            min_cash_buffer=Decimal("100000.00"),
            liquidity_gap=Decimal("0.00"),
        ),
    ])
    db.commit()

    db.add(
        Invoice(
            invoice_id=101,
            supplier_id="SUP-1",
            buyer_id="BUY-1",
            invoice_amount=Decimal("50000.00"),
            invoice_date=AS_OF,
            due_date=AS_OF + timedelta(days=5),
            invoice_status="open",
        )
    )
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
        "admin1_headers": _hdr(admin1),
        "finance1_headers": _hdr(fin1),
        "analyst1_headers": _hdr(analyst1),
        "admin2_headers": _hdr(admin2),
    }

    app.dependency_overrides.clear()
    db.close()


def test_forecast_rbac_and_404_when_none(forecast_api_setup):
    s = forecast_api_setup
    c = s["client"]

    # Unauthenticated -> 401
    assert c.get("/forecast").status_code == 401
    assert c.post("/forecast/refresh").status_code == 401
    assert c.get("/forecast/latest").status_code == 401

    # No persisted forecast yet -> 404
    r_404 = c.get("/forecast/latest", headers=s["analyst1_headers"])
    assert r_404.status_code == 404

    # All authenticated roles get 200 on GET /forecast; analyst gets 403 on POST /forecast/refresh
    for hdr in (s["admin1_headers"], s["finance1_headers"], s["analyst1_headers"]):
        r_get = c.get("/forecast", headers=hdr)
        assert r_get.status_code == 200
        g_body = r_get.json()
        assert g_body["accuracy_note"] == ACCURACY_NOTE
        assert len(g_body["horizons"]) == 2
        assert {h["horizon_days"] for h in g_body["horizons"]} == {7, 30}
        assert all(h["min_balance"] is not None and h["net"] is not None for h in g_body["horizons"])

    assert s["db"].query(Forecast).count() == 0  # GET does not persist

    r_forbid = c.post("/forecast/refresh", headers=s["analyst1_headers"])
    assert r_forbid.status_code == 403


def test_forecast_idempotent_persistence_shape_and_isolation(forecast_api_setup):
    s = forecast_api_setup
    c = s["client"]

    # Admin & finance_manager can refresh; running twice stays idempotent (2 rows: 7d and 30d)
    r1 = c.post("/forecast/refresh", headers=s["admin1_headers"])
    assert r1.status_code == 200
    r2 = c.post("/forecast/refresh", headers=s["finance1_headers"])
    assert r2.status_code == 200

    rows_c1 = s["db"].query(Forecast).filter(Forecast.company_id == 1).all()
    assert len(rows_c1) == 2
    assert {r.horizon_days for r in rows_c1} == {7, 30}
    assert all(r.confidence_score is None for r in rows_c1)

    body = r2.json()
    assert body["company_id"] == 1
    assert body["accuracy_note"] == ACCURACY_NOTE
    assert len(body["series"]) == 30
    assert len(body["assumptions"]) > 0
    assert len(body["horizons"]) == 2

    # GET /forecast/latest returns persisted rows for company 1
    r_latest_c1 = c.get("/forecast/latest", headers=s["analyst1_headers"])
    assert r_latest_c1.status_code == 200
    assert r_latest_c1.json()["company_id"] == 1
    assert r_latest_c1.json()["accuracy_note"] == ACCURACY_NOTE

    # Company 2 has no persisted forecast -> 404 (isolated from company 1)
    r_latest_c2 = c.get("/forecast/latest", headers=s["admin2_headers"])
    assert r_latest_c2.status_code == 404

    # Company 2 GET /forecast returns company 2's own balance, not company 1's
    r_get_c2 = c.get("/forecast", headers=s["admin2_headers"])
    assert r_get_c2.status_code == 200
    assert r_get_c2.json()["company_id"] == 2
    assert r_get_c2.json()["opening_balance"] == "200000.00"
