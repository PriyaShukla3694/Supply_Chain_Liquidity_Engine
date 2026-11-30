from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.clock import business_today
from app.core.security import create_access_token, get_password_hash
from app.db.session import Base, get_db
from app.main import app
from app.models.audit_log import AuditLog
from app.models.buyer import Buyer
from app.models.company import Company
from app.models.discount_offer import DiscountOffer
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.models.user import User


@pytest.fixture
def discount_audit_setup():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()

    today = business_today()

    company = Company(id=1, name="Acme Logistics", industry="Supply Chain")
    db.add(company)
    db.commit()

    hashed = get_password_hash("Secret123!")
    finance_user = User(
        id=1,
        username="finance1",
        email="finance1@acme.com",
        hashed_password=hashed,
        role="finance_manager",
        company_id=1,
        is_active=True,
    )
    analyst_user = User(
        id=2,
        username="analyst1",
        email="analyst1@acme.com",
        hashed_password=hashed,
        role="analyst",
        company_id=1,
        is_active=True,
    )
    db.add_all([finance_user, analyst_user])
    db.commit()

    supplier = Supplier(
        supplier_id="SUP-1",
        name="Supplier One",
        company_id=1,
        is_active=True,
    )
    db.add(supplier)
    db.commit()

    buyer = Buyer(
        buyer_id="BUY-1",
        country_code="IN",
        primary_supplier_id="SUP-1",
        credit_limit=Decimal("1000000.00"),
        tier="A",
        blacklisted=False,
        disputed_flag=False,
    )
    buyer_for_create = Buyer(
        buyer_id="BUY-2",
        country_code="IN",
        primary_supplier_id="SUP-1",
        credit_limit=Decimal("1000000.00"),
        tier="A",
        blacklisted=False,
        disputed_flag=False,
    )
    db.add_all([buyer, buyer_for_create])
    db.commit()

    # Large eligible invoice (>= 50k, >= 10 days to due)
    inv_open = Invoice(
        invoice_id=1001,
        supplier_id="SUP-1",
        buyer_id="BUY-1",
        invoice_amount=Decimal("250000.00"),
        invoice_date=today - timedelta(days=5),
        due_date=today + timedelta(days=30),
        invoice_status="open",
        disputed=False,
    )
    inv_for_create = Invoice(
        invoice_id=1002,
        supplier_id="SUP-1",
        buyer_id="BUY-2",
        invoice_amount=Decimal("80000.00"),
        invoice_date=today - timedelta(days=2),
        due_date=today + timedelta(days=25),
        invoice_status="open",
        disputed=False,
    )
    db.add_all([inv_open, inv_for_create])
    db.commit()

    rec_payload = {
        "invoice_id": 1001,
        "buyer_id": "BUY-1",
        "offered_rate_pct": "0.0200",
        "discount_amount": "5000.00",
        "net_payable_if_accepted": "245000.00",
        "requires_approval": True,
    }
    offer_recommended = DiscountOffer(
        offer_id="OFF-REC-1001",
        invoice_id=1001,
        buyer_id="BUY-1",
        offer_date=today,
        deadline_date=today + timedelta(days=7),
        invoice_amount=Decimal("250000.00"),
        offered_rate_pct=Decimal("0.0200"),
        discount_amount=Decimal("5000.00"),
        net_payable_if_accepted=Decimal("245000.00"),
        days_accelerated=0,
        status="recommended",
        recommended_by="optimizer",
        requires_approval=True,
        recommendation_payload=rec_payload,
    )
    offer_expired = DiscountOffer(
        offer_id="OFF-EXP-1001",
        invoice_id=1001,
        buyer_id="BUY-1",
        offer_date=today - timedelta(days=10),
        deadline_date=today - timedelta(days=1),
        invoice_amount=Decimal("250000.00"),
        offered_rate_pct=Decimal("0.0200"),
        discount_amount=Decimal("5000.00"),
        net_payable_if_accepted=Decimal("245000.00"),
        days_accelerated=0,
        status="recommended",
        recommended_by="optimizer",
        requires_approval=True,
        recommendation_payload=rec_payload,
    )
    db.add_all([offer_recommended, offer_expired])
    db.commit()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    finance_token = create_access_token(
        data={"sub": finance_user.username, "role": finance_user.role, "company_id": 1}
    )
    analyst_token = create_access_token(
        data={"sub": analyst_user.username, "role": analyst_user.role, "company_id": 1}
    )

    yield {
        "client": client,
        "db": db,
        "finance_headers": {"Authorization": f"Bearer {finance_token}"},
        "analyst_headers": {"Authorization": f"Bearer {analyst_token}"},
        "finance_user": finance_user,
        "rec_payload": rec_payload,
    }

    app.dependency_overrides.clear()
    db.close()


def test_approve_writes_single_audit_row(discount_audit_setup):
    s = discount_audit_setup
    resp = s["client"].put(
        "/discounts/offers/OFF-REC-1001/approve",
        headers=s["finance_headers"],
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "offered"

    audits = (
        s["db"]
        .query(AuditLog)
        .filter(AuditLog.entity_id == "OFF-REC-1001")
        .all()
    )
    assert len(audits) == 1
    audit = audits[0]
    assert audit.user_id == s["finance_user"].id
    assert audit.action == "DISCOUNT_OFFER_APPROVED"
    assert audit.entity_type == "discount_offer"
    assert audit.payload["old_status"] == "recommended"
    assert audit.payload["new_status"] == "offered"
    assert "timestamp" in audit.payload
    assert audit.payload["recommendation_payload"] == s["rec_payload"]


def test_reject_writes_single_audit_row_with_reason(discount_audit_setup):
    s = discount_audit_setup
    resp = s["client"].put(
        "/discounts/offers/OFF-REC-1001/reject",
        json={"reason": "Margin too tight this week"},
        headers=s["finance_headers"],
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "rejected"

    audits = (
        s["db"]
        .query(AuditLog)
        .filter(AuditLog.entity_id == "OFF-REC-1001")
        .all()
    )
    assert len(audits) == 1
    audit = audits[0]
    assert audit.user_id == s["finance_user"].id
    assert audit.action == "DISCOUNT_OFFER_REJECTED"
    assert audit.entity_type == "discount_offer"
    assert audit.payload["old_status"] == "recommended"
    assert audit.payload["new_status"] == "rejected"
    assert audit.payload["reason"] == "Margin too tight this week"
    assert "timestamp" in audit.payload
    assert audit.payload["recommendation_payload"] == s["rec_payload"]


def test_create_offer_writes_audit_row(discount_audit_setup):
    s = discount_audit_setup
    resp = s["client"].post(
        "/discounts/offers",
        json={"invoice_id": 1002, "buyer_id": "BUY-2"},
        headers=s["finance_headers"],
    )
    assert resp.status_code == 200
    offer_id = resp.json()["offer_id"]

    audits = s["db"].query(AuditLog).filter(AuditLog.entity_id == offer_id).all()
    assert len(audits) == 1
    assert audits[0].action == "DISCOUNT_OFFER_CREATED"
    assert audits[0].user_id == s["finance_user"].id
    assert audits[0].payload["old_status"] is None
    assert audits[0].payload["new_status"] == resp.json()["status"]
    assert audits[0].payload["recommendation_payload"] == resp.json()["recommendation_payload"]


def test_failed_approval_expired_or_wrong_status_writes_no_audit(discount_audit_setup):
    s = discount_audit_setup

    # 1. Expired offer
    resp_exp = s["client"].put(
        "/discounts/offers/OFF-EXP-1001/approve",
        headers=s["finance_headers"],
    )
    assert resp_exp.status_code == 400
    assert s["db"].query(AuditLog).count() == 0

    # 2. Approve once, then second approval fails (wrong status: 'offered')
    resp_ok = s["client"].put(
        "/discounts/offers/OFF-REC-1001/approve",
        headers=s["finance_headers"],
    )
    assert resp_ok.status_code == 200
    assert s["db"].query(AuditLog).count() == 1

    resp_dup = s["client"].put(
        "/discounts/offers/OFF-REC-1001/approve",
        headers=s["finance_headers"],
    )
    assert resp_dup.status_code == 400
    assert s["db"].query(AuditLog).count() == 1

    # 3. Rejecting an already-'offered' offer also fails and writes no audit
    resp_rej = s["client"].put(
        "/discounts/offers/OFF-REC-1001/reject",
        headers=s["finance_headers"],
    )
    assert resp_rej.status_code == 400
    assert s["db"].query(AuditLog).count() == 1


def test_analyst_role_gets_403_and_writes_no_audit(discount_audit_setup):
    s = discount_audit_setup

    r_create = s["client"].post(
        "/discounts/offers",
        json={"invoice_id": 1002, "buyer_id": "BUY-1"},
        headers=s["analyst_headers"],
    )
    r_approve = s["client"].put(
        "/discounts/offers/OFF-REC-1001/approve",
        headers=s["analyst_headers"],
    )
    r_reject = s["client"].put(
        "/discounts/offers/OFF-REC-1001/reject",
        headers=s["analyst_headers"],
    )

    assert r_create.status_code == 403
    assert r_approve.status_code == 403
    assert r_reject.status_code == 403
    assert s["db"].query(AuditLog).count() == 0

