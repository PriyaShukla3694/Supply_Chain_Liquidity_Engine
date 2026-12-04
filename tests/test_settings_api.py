from datetime import date, datetime, timedelta, timezone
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
from app.models.audit_log import AuditLog
from app.models.buyer import Buyer
from app.models.company import Company
from app.models.discount_offer import DiscountOffer
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.models.user import User
from app.services import discount_optimizer

AS_OF = date(2025, 3, 15)


@pytest.fixture
def settings_setup(monkeypatch):
    monkeypatch.setattr(settings, "REFERENCE_DATE", AS_OF)
    monkeypatch.setattr(settings, "BUSINESS_AS_OF_DATE", AS_OF)
    monkeypatch.setattr(discount_optimizer, "_predict_invoice_late_prob", lambda db, inv_id: 0.40)

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()

    db.add_all([
        Company(id=1, name="Acme Corp", industry="Manufacturing"),
        Company(id=2, name="Beta Corp", industry="Retail"),
    ])
    db.commit()

    hashed = get_password_hash("Secret123!")
    admin1 = User(id=1, username="admin1", email="admin1@acme.com", hashed_password=hashed, role="admin", company_id=1, is_active=True)
    fin1 = User(id=2, username="finance1", email="fin1@acme.com", hashed_password=hashed, role="finance_manager", company_id=1, is_active=True)
    analyst1 = User(id=3, username="analyst1", email="an1@acme.com", hashed_password=hashed, role="analyst", company_id=1, is_active=True)
    admin2 = User(id=4, username="admin2", email="admin2@beta.com", hashed_password=hashed, role="admin", company_id=2, is_active=True)
    db.add_all([admin1, fin1, analyst1, admin2])
    db.commit()

    db.add_all([
        Supplier(supplier_id="SUP-1", name="Supplier 1", company_id=1, is_active=True),
        Supplier(supplier_id="SUP-2", name="Supplier 2", company_id=2, is_active=True),
    ])
    db.commit()

    db.add_all([
        Buyer(
            buyer_id="BUY-1",
            country_code="IN",
            primary_supplier_id="SUP-1",
            credit_limit=Decimal("1000000.00"),
            tier="A",
            discount_responsiveness=Decimal("5.0"),
        ),
        Buyer(
            buyer_id="BUY-2",
            country_code="IN",
            primary_supplier_id="SUP-2",
            credit_limit=Decimal("1000000.00"),
            tier="A",
            discount_responsiveness=Decimal("5.0"),
        ),
    ])
    db.commit()

    db.add_all([
        Invoice(
            invoice_id=101,
            supplier_id="SUP-1",
            buyer_id="BUY-1",
            invoice_amount=Decimal("200000.00"),
            invoice_date=AS_OF - timedelta(days=5),
            due_date=AS_OF + timedelta(days=25),
            invoice_status="open",
            disputed=False,
        ),
        Invoice(
            invoice_id=201,
            supplier_id="SUP-2",
            buyer_id="BUY-2",
            invoice_amount=Decimal("100000.00"),
            invoice_date=AS_OF - timedelta(days=5),
            due_date=AS_OF + timedelta(days=25),
            invoice_status="open",
            disputed=False,
        ),
    ])
    db.commit()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    def _hdr(u: User) -> dict[str, str]:
        tok = create_access_token(data={"sub": u.username, "role": u.role, "company_id": u.company_id})
        return {"Authorization": f"Bearer {tok}"}

    yield {
        "client": client,
        "db": db,
        "admin1_headers": _hdr(admin1),
        "finance1_headers": _hdr(fin1),
        "analyst1_headers": _hdr(analyst1),
        "admin2_headers": _hdr(admin2),
        "admin1": admin1,
        "fin1": fin1,
        "analyst1": analyst1,
        "admin2": admin2,
    }

    app.dependency_overrides.clear()
    db.close()


def test_settings_rbac_all_endpoints(settings_setup):
    s = settings_setup
    c = s["client"]
    endpoints = [
        ("GET", "/settings/business-rules", None),
        ("PUT", "/settings/business-rules/optimizer.delay_cost_factor", {"value": 0.05, "reason": "Test"}),
        ("GET", "/settings/audit-logs", None),
        ("GET", "/settings/system-info", None),
        ("GET", "/settings/users", None),
        ("PUT", "/settings/users/3/role", {"role": "finance_manager", "reason": "Promotion"}),
    ]
    for method, path, body in endpoints:
        assert c.request(method, path, json=body).status_code == 401
        assert c.request(method, path, json=body, headers=s["analyst1_headers"]).status_code == 403
        assert c.request(method, path, json=body, headers=s["finance1_headers"]).status_code == 403
        assert c.request(method, path, json=body, headers=s["admin1_headers"]).status_code == 200


def test_business_rules_locked_refused_and_validation(settings_setup):
    s = settings_setup
    c = s["client"]

    # Locked keys return 403
    for locked_key in (
        "tier_max_discounts",
        "discount_eligibility",
        "human_approval_thresholds",
        "weekly_budget_formula",
        "buyer_offer_cooldown_days",
    ):
        resp = c.put(
            f"/settings/business-rules/{locked_key}",
            json={"value": {"x": 1}, "reason": "Attempt override"},
            headers=s["admin1_headers"],
        )
        assert resp.status_code == 403

    # Validation errors return 422
    bad_cases = [
        ("optimizer.delay_cost_factor", {"value": 0, "reason": "zero"}),
        ("optimizer.delay_cost_factor", {"value": 0.25, "reason": "too high"}),
        ("optimizer.delay_cost_factor", {"value": True, "reason": "bool"}),
        ("optimizer.p_accept_scale", {"value": 0.10, "reason": "too high"}),
        ("forecast.include_pipeline", {"value": "yes", "reason": "not bool"}),
        ("optimizer.delay_cost_factor", {"value": 0.05, "reason": "   "}),
    ]
    for key, payload in bad_cases:
        resp = c.put(f"/settings/business-rules/{key}", json=payload, headers=s["admin1_headers"])
        assert resp.status_code == 422


def test_rule_update_writes_audit_and_optimizer_uses_new_delay_cost_factor(settings_setup):
    s = settings_setup
    c = s["client"]
    db = s["db"]

    before_rec = c.get("/discounts/recommendations", headers=s["admin1_headers"])
    assert before_rec.status_code == 200
    ebv_before = Decimal(before_rec.json()["recommendations"][0]["ebv"])

    upd = c.put(
        "/settings/business-rules/optimizer.delay_cost_factor",
        json={"value": 0.08, "reason": "Higher financing cost"},
        headers=s["admin1_headers"],
    )
    assert upd.status_code == 200
    assert upd.json()["value"] == 0.08

    audits = db.query(AuditLog).filter(AuditLog.action == "SETTINGS_RULE_CHANGED").all()
    assert len(audits) == 1
    assert audits[0].user_id == s["admin1"].id
    assert audits[0].entity_id == "optimizer.delay_cost_factor"
    assert audits[0].payload["old_value"] == 0.03
    assert audits[0].payload["new_value"] == 0.08
    assert audits[0].payload["reason"] == "Higher financing cost"

    after_rec = c.get("/discounts/recommendations", headers=s["admin1_headers"])
    assert after_rec.status_code == 200
    ebv_after = Decimal(after_rec.json()["recommendations"][0]["ebv"])
    assert ebv_after > ebv_before


def test_user_role_update_and_self_change_refused(settings_setup):
    s = settings_setup
    c = s["client"]
    db = s["db"]

    # Self role change refused
    self_resp = c.put(
        f"/settings/users/{s['admin1'].id}/role",
        json={"role": "analyst", "reason": "Self demote"},
        headers=s["admin1_headers"],
    )
    assert self_resp.status_code == 400

    # Cross-company user returns 404
    cross_resp = c.put(
        f"/settings/users/{s['admin2'].id}/role",
        json={"role": "analyst", "reason": "Cross tenant"},
        headers=s["admin1_headers"],
    )
    assert cross_resp.status_code == 404

    # Valid role change writes audit row
    ok_resp = c.put(
        f"/settings/users/{s['analyst1'].id}/role",
        json={"role": "finance_manager", "reason": "Promoted"},
        headers=s["admin1_headers"],
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["role"] == "finance_manager"

    audits = db.query(AuditLog).filter(AuditLog.action == "USER_ROLE_CHANGED").all()
    assert len(audits) == 1
    assert audits[0].payload["old_role"] == "analyst"
    assert audits[0].payload["new_role"] == "finance_manager"


def test_audit_logs_filters_pagination_and_isolation(settings_setup):
    s = settings_setup
    c = s["client"]
    db = s["db"]

    now = datetime.now(timezone.utc)
    db.add_all([
        AuditLog(user_id=s["admin1"].id, action="SETTINGS_RULE_CHANGED", entity_type="business_rule", entity_id="k1", payload={"old_value": 1, "new_value": 2}, created_at=now - timedelta(hours=3)),
        AuditLog(user_id=s["fin1"].id, action="DISCOUNT_OFFER_CREATED", entity_type="discount_offer", entity_id="OFF-1", payload={"new_status": "offered"}, created_at=now - timedelta(hours=2)),
        AuditLog(user_id=s["admin1"].id, action="USER_ROLE_CHANGED", entity_type="user", entity_id="3", payload={"old_role": "analyst", "new_role": "finance_manager"}, created_at=now - timedelta(hours=1)),
        AuditLog(user_id=s["admin2"].id, action="SETTINGS_RULE_CHANGED", entity_type="business_rule", entity_id="k2", payload={"old_value": 1, "new_value": 3}, created_at=now),
    ])
    db.commit()

    r_all = c.get("/settings/audit-logs?limit=2&offset=0", headers=s["admin1_headers"])
    assert r_all.status_code == 200
    body = r_all.json()
    assert body["total"] == 3  # Company 2 excluded
    assert len(body["items"]) == 2
    assert body["items"][0]["action"] == "USER_ROLE_CHANGED"  # Newest first
    assert body["items"][0]["user_email"] == "admin1@acme.com"

    r_act = c.get("/settings/audit-logs?action=DISCOUNT_OFFER_CREATED", headers=s["admin1_headers"])
    assert r_act.status_code == 200
    assert r_act.json()["total"] == 1

    r_uid = c.get(f"/settings/audit-logs?user_id={s['admin1'].id}", headers=s["admin1_headers"])
    assert r_uid.status_code == 200
    assert r_uid.json()["total"] == 2

    # limit > 200 -> 422
    assert c.get("/settings/audit-logs?limit=201", headers=s["admin1_headers"]).status_code == 422


def test_system_info_no_secrets(settings_setup):
    s = settings_setup
    c = s["client"]

    resp = c.get("/settings/system-info", headers=s["admin1_headers"])
    assert resp.status_code == 200
    assert "api_key" not in resp.text.lower()
    data = resp.json()
    assert data["business_as_of_date"] == "2025-03-15"
    assert data["payment_model"]["preliminary"] is True
    assert data["counts"]["invoices"] == 1
    assert data["counts"]["open_invoices"] == 1
    assert data["counts"]["buyers"] == 1


def test_locked_spec_references_match_business_rules_headings(settings_setup):
    import re
    from pathlib import Path

    doc_path = Path(__file__).resolve().parents[1] / "business_rules.md"
    headings: dict[str, str] = {}
    for line in doc_path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^##\s+(\d+)\.\s+(.+?)\s*$", line)
        if m:
            headings[m.group(1)] = m.group(2)

    resp = settings_setup["client"].get("/settings/business-rules", headers=settings_setup["admin1_headers"])
    assert resp.status_code == 200
    locked_rules = [r for r in resp.json()["rules"] if r["source"] == "locked"]
    assert len(locked_rules) == 5

    for rule in locked_rules:
        m = re.match(r"^business_rules\.md section (\d+): (.+)$", rule["spec_reference"])
        assert m is not None, f"Unexpected spec_reference format for {rule['key']}: {rule['spec_reference']}"
        sec_num, sec_title = m.group(1), m.group(2)
        assert sec_num in headings, f"Section {sec_num} missing from business_rules.md"
        assert headings[sec_num] == sec_title


def test_admin_create_and_remove_user(settings_setup):
    s = settings_setup
    c = s["client"]
    db = s["db"]

    # Non-admin blocked
    assert (
        c.post(
            "/settings/users",
            json={"username": "newbie", "password": "secret123", "role": "analyst"},
            headers=s["finance1_headers"],
        ).status_code
        == 403
    )

    # Admin creates user
    create_resp = c.post(
        "/settings/users",
        json={
            "username": "new_analyst",
            "email": "new_analyst@acme.com",
            "password": "secret123",
            "role": "analyst",
        },
        headers=s["admin1_headers"],
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["username"] == "new_analyst"
    assert created["email"] == "new_analyst@acme.com"
    assert created["role"] == "analyst"
    assert created["is_active"] is True

    # Duplicate username -> 409
    dup_resp = c.post(
        "/settings/users",
        json={"username": "new_analyst", "password": "secret123", "role": "analyst"},
        headers=s["admin1_headers"],
    )
    assert dup_resp.status_code == 409

    # Self-removal blocked -> 400
    assert c.delete(f"/settings/users/{s['admin1'].id}", headers=s["admin1_headers"]).status_code == 400

    # Cross-company removal blocked -> 404
    assert c.delete(f"/settings/users/{s['admin2'].id}", headers=s["admin1_headers"]).status_code == 404

    # Admin removes newly created user -> is_active becomes False
    del_resp = c.delete(
        f"/settings/users/{created['id']}?reason=Left+team",
        headers=s["admin1_headers"],
    )
    assert del_resp.status_code == 200
    assert del_resp.json()["is_active"] is False

    # Audit logs recorded both actions
    actions = {log.action for log in db.query(AuditLog).all()}
    assert "USER_CREATED" in actions
    assert "USER_REMOVED" in actions

