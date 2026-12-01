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
from app.models.company import Company
from app.models.discount_offer import DiscountOffer
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.models.user import User

BUSINESS_DATE = date(2025, 3, 17)


@pytest.fixture
def discounts_api_setup(monkeypatch):
    monkeypatch.setattr(settings, "REFERENCE_DATE", BUSINESS_DATE)

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()

    c1 = Company(id=1, name="Acme Logistics", industry="Supply Chain")
    c2 = Company(id=2, name="Beta Retail", industry="Retail")
    db.add_all([c1, c2])
    db.commit()

    hashed = get_password_hash("Secret123!")
    admin_c1 = User(id=1, username="admin1", email="a1@c1.com", hashed_password=hashed, role="admin", company_id=1, is_active=True)
    finance_c1 = User(id=2, username="finance1", email="f1@c1.com", hashed_password=hashed, role="finance_manager", company_id=1, is_active=True)
    analyst_c1 = User(id=3, username="analyst1", email="an1@c1.com", hashed_password=hashed, role="analyst", company_id=1, is_active=True)
    admin_c2 = User(id=4, username="admin2", email="a2@c2.com", hashed_password=hashed, role="admin", company_id=2, is_active=True)
    db.add_all([admin_c1, finance_c1, analyst_c1, admin_c2])
    db.commit()

    s1 = Supplier(supplier_id="SUP-1", name="Supplier C1", company_id=1, is_active=True)
    s2 = Supplier(supplier_id="SUP-2", name="Supplier C2", company_id=2, is_active=True)
    db.add_all([s1, s2])
    db.commit()

    b1 = Buyer(buyer_id="BUY-1", country_code="IN", primary_supplier_id="SUP-1", credit_limit=Decimal("1000000.00"), tier="A")
    b1_create = Buyer(buyer_id="BUY-1B", country_code="IN", primary_supplier_id="SUP-1", credit_limit=Decimal("1000000.00"), tier="A")
    b2 = Buyer(buyer_id="BUY-2", country_code="IN", primary_supplier_id="SUP-2", credit_limit=Decimal("1000000.00"), tier="A")
    db.add_all([b1, b1_create, b2])
    db.commit()

    inv_c1 = Invoice(
        invoice_id=101,
        supplier_id="SUP-1",
        buyer_id="BUY-1",
        invoice_amount=Decimal("200000.00"),
        invoice_date=BUSINESS_DATE - timedelta(days=5),
        due_date=BUSINESS_DATE + timedelta(days=20),
        invoice_status="open",
        disputed=False,
    )
    inv_c1_create = Invoice(
        invoice_id=102,
        supplier_id="SUP-1",
        buyer_id="BUY-1B",
        invoice_amount=Decimal("80000.00"),
        invoice_date=BUSINESS_DATE - timedelta(days=2),
        due_date=BUSINESS_DATE + timedelta(days=20),
        invoice_status="open",
        disputed=False,
    )
    inv_c2 = Invoice(
        invoice_id=201,
        supplier_id="SUP-2",
        buyer_id="BUY-2",
        invoice_amount=Decimal("150000.00"),
        invoice_date=BUSINESS_DATE - timedelta(days=3),
        due_date=BUSINESS_DATE + timedelta(days=20),
        invoice_status="open",
        disputed=False,
    )
    db.add_all([inv_c1, inv_c1_create, inv_c2])
    db.commit()

    offer_rec = DiscountOffer(
        offer_id="OFF-C1-REC",
        invoice_id=101,
        buyer_id="BUY-1",
        offer_date=BUSINESS_DATE,
        deadline_date=BUSINESS_DATE + timedelta(days=7),
        invoice_amount=Decimal("200000.00"),
        offered_rate_pct=Decimal("0.0150"),
        discount_amount=Decimal("3000.00"),
        net_payable_if_accepted=Decimal("197000.00"),
        days_accelerated=0,
        status="recommended",
        recommended_by="optimizer",
        requires_approval=True,
    )
    offer_offered = DiscountOffer(
        offer_id="OFF-C1-OFFERED",
        invoice_id=101,
        buyer_id="BUY-1",
        offer_date=BUSINESS_DATE,
        deadline_date=BUSINESS_DATE + timedelta(days=7),
        invoice_amount=Decimal("200000.00"),
        offered_rate_pct=Decimal("0.0150"),
        discount_amount=Decimal("3000.00"),
        net_payable_if_accepted=Decimal("197000.00"),
        days_accelerated=0,
        status="offered",
        recommended_by="optimizer",
        requires_approval=True,
    )
    offer_expired = DiscountOffer(
        offer_id="OFF-C1-EXP",
        invoice_id=101,
        buyer_id="BUY-1",
        offer_date=BUSINESS_DATE - timedelta(days=10),
        deadline_date=BUSINESS_DATE - timedelta(days=1),
        invoice_amount=Decimal("200000.00"),
        offered_rate_pct=Decimal("0.0150"),
        discount_amount=Decimal("3000.00"),
        net_payable_if_accepted=Decimal("197000.00"),
        days_accelerated=0,
        status="recommended",
        recommended_by="optimizer",
        requires_approval=True,
    )
    offer_c2 = DiscountOffer(
        offer_id="OFF-C2-REC",
        invoice_id=201,
        buyer_id="BUY-2",
        offer_date=BUSINESS_DATE,
        deadline_date=BUSINESS_DATE + timedelta(days=7),
        invoice_amount=Decimal("150000.00"),
        offered_rate_pct=Decimal("0.0150"),
        discount_amount=Decimal("2250.00"),
        net_payable_if_accepted=Decimal("147750.00"),
        days_accelerated=0,
        status="recommended",
        recommended_by="optimizer",
        requires_approval=True,
    )
    db.add_all([offer_rec, offer_offered, offer_expired, offer_c2])
    db.commit()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    def _hdr(user: User):
        tok = create_access_token(
            data={"sub": user.username, "role": user.role, "company_id": user.company_id}
        )
        return {"Authorization": f"Bearer {tok}"}

    yield {
        "client": client,
        "db": db,
        "admin_c1": admin_c1,
        "finance_c1": finance_c1,
        "admin_headers": _hdr(admin_c1),
        "finance_headers": _hdr(finance_c1),
        "analyst_headers": _hdr(analyst_c1),
        "admin_c2_headers": _hdr(admin_c2),
    }

    app.dependency_overrides.clear()
    db.close()


def test_rbac_admin_finance_analyst_unauthenticated(discounts_api_setup):
    s = discounts_api_setup
    c = s["client"]

    # Unauthenticated -> 401
    assert c.get("/discounts/recommendations").status_code == 401
    assert c.post("/discounts/offers", json={"invoice_id": 102, "buyer_id": "BUY-1B"}).status_code == 401
    assert c.put("/discounts/offers/OFF-C1-REC/approve").status_code == 401
    assert c.put("/discounts/offers/OFF-C1-REC/reject").status_code == 401

    # Analyst -> 403
    assert c.get("/discounts/recommendations", headers=s["analyst_headers"]).status_code == 403
    assert c.post("/discounts/offers", json={"invoice_id": 102, "buyer_id": "BUY-1B"}, headers=s["analyst_headers"]).status_code == 403
    assert c.put("/discounts/offers/OFF-C1-REC/approve", headers=s["analyst_headers"]).status_code == 403
    assert c.put("/discounts/offers/OFF-C1-REC/reject", headers=s["analyst_headers"]).status_code == 403

    # Admin and Finance Manager -> 200
    assert c.get("/discounts/recommendations", headers=s["admin_headers"]).status_code == 200
    assert c.get("/discounts/recommendations", headers=s["finance_headers"]).status_code == 200


def test_approve_sets_approved_by_and_at_and_rejects_invalid(discounts_api_setup):
    s = discounts_api_setup
    c = s["client"]

    # Non-'recommended' offer fails
    assert c.put("/discounts/offers/OFF-C1-OFFERED/approve", headers=s["admin_headers"]).status_code == 400

    # Expired offer fails
    assert c.put("/discounts/offers/OFF-C1-EXP/approve", headers=s["admin_headers"]).status_code == 400

    # Valid approval sets status='offered', approved_by, approved_at
    resp = c.put("/discounts/offers/OFF-C1-REC/approve", headers=s["finance_headers"])
    assert resp.status_code == 200
    assert resp.json()["status"] == "offered"

    offer = s["db"].query(DiscountOffer).filter(DiscountOffer.offer_id == "OFF-C1-REC").first()
    assert offer.approved_by == s["finance_c1"].id
    assert offer.approved_at is not None


def test_create_offer_and_company_isolation(discounts_api_setup):
    s = discounts_api_setup
    c = s["client"]

    # Company 1 recommendations must NOT include Company 2 invoice 201
    recs_c1 = c.get("/discounts/recommendations", headers=s["admin_headers"])
    assert recs_c1.status_code == 200
    rec_ids = {r["invoice_id"] for r in recs_c1.json()["recommendations"]}
    assert 201 not in rec_ids

    # Company 2 user cannot approve Company 1's offer -> 403 or 404
    cross_approve = c.put("/discounts/offers/OFF-C1-REC/approve", headers=s["admin_c2_headers"])
    assert cross_approve.status_code in (403, 404)

    # Company 2 user cannot reject Company 1's offer -> 403 or 404
    cross_reject = c.put("/discounts/offers/OFF-C1-REC/reject", headers=s["admin_c2_headers"])
    assert cross_reject.status_code in (403, 404)

    # Company 1 user can create an offer for its own invoice 102
    created = c.post(
        "/discounts/offers",
        json={"invoice_id": 102, "buyer_id": "BUY-1B"},
        headers=s["admin_headers"],
    )
    assert created.status_code == 200
    assert created.json()["invoice_id"] == 102
