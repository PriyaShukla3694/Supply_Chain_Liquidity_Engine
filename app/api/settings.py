from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_roles
from app.core.business_rules import DEFAULT_BUSINESS_RULES, set_business_rule
from app.core.config import settings
from app.core.security import get_password_hash
from app.models.audit_log import AuditLog
from app.models.business_rule import BusinessRule
from app.models.buyer import Buyer
from app.models.discount_offer import DiscountOffer
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.models.user import User
from app.schemas.forecast import ACCURACY_NOTE
from app.schemas.settings import (
    AiModelsInfo,
    AuditLogEntry,
    AuditLogsResponse,
    BusinessRuleItem,
    BusinessRulesResponse,
    BusinessRuleUpdateRequest,
    ForecastModelInfo,
    PaymentModelInfo,
    SettingsUserItem,
    SettingsUsersResponse,
    SystemCountsInfo,
    SystemInfoResponse,
    UserCreateRequest,
    UserRoleUpdateRequest,
)
from app.services.buyer_scoring import get_business_as_of_date
from app.services.prediction import DEFAULT_THRESHOLD, MODEL_VERSION
from app.services.rag_retrieval import get_retrieval_mode

router = APIRouter(prefix="/settings", tags=["Settings"])

LOCKED_RULE_SPECS: dict[str, str] = {
    "tier_max_discounts": "business_rules.md section 4: Discount Rates & Tier Caps",
    "discount_eligibility": "business_rules.md section 5: Eligibility Criteria for a Discount Offer",
    "human_approval_thresholds": "business_rules.md section 8: Human Approval Governance",
    "weekly_budget_formula": "business_rules.md section 6: Optimizer Objective & Constraints",
    "buyer_offer_cooldown_days": "business_rules.md section 6: Optimizer Objective & Constraints",
}

EDITABLE_ASSUMPTIONS: dict[str, dict[str, Any]] = {
    "optimizer.delay_cost_factor": {
        "parent": "optimizer",
        "field": "delay_cost_factor",
        "spec": "docs/optimizer.md",
    },
    "optimizer.p_accept_scale": {
        "parent": "optimizer",
        "field": "p_accept_scale",
        "spec": "docs/optimizer.md",
    },
    "forecast.include_pipeline": {
        "parent": "forecast",
        "field": "include_pipeline",
        "spec": "docs/forecast.md",
    },
}

READONLY_ASSUMPTIONS: dict[str, dict[str, Any]] = {
    "forecast.opening_balance": {
        "parent": "forecast",
        "field": "opening_balance",
        "spec": "docs/forecast.md",
    },
    "forecast.urgency_override": {
        "parent": None,
        "field": None,
        "spec": "docs/optimizer.md (use PUT /forecast/override)",
    },
}


def _require_company(user: User) -> int:
    if user.company_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User is not associated with a company.",
        )
    return user.company_id


def _load_ml_metrics() -> dict[str, Any]:
    metrics_path = Path(__file__).resolve().parents[2] / "docs" / "ml_metrics.json"
    if not metrics_path.exists():
        return {}
    try:
        return json.loads(metrics_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _summarize_payload(payload: Any) -> str:
    if not isinstance(payload, dict) or not payload:
        return ""
    parts: list[str] = []
    for k in ("key", "reason", "invoice_id", "buyer_id", "old_value", "new_value", "old_role", "new_role"):
        if k in payload and payload[k] is not None:
            parts.append(f"{k}={payload[k]}")
    if not parts:
        raw = json.dumps(payload, default=str)
        return raw[:140] + ("..." if len(raw) > 140 else "")
    summary = ", ".join(parts)
    return summary[:160] + ("..." if len(summary) > 160 else "")


def _validate_assumption_value(key: str, value: Any) -> Any:
    if key == "optimizer.delay_cost_factor":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="optimizer.delay_cost_factor must be a number in (0, 0.20].",
            )
        num = float(value)
        if not (0.0 < num <= 0.20):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="optimizer.delay_cost_factor must satisfy 0 < x <= 0.20.",
            )
        return num

    if key == "optimizer.p_accept_scale":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="optimizer.p_accept_scale must be a number in (0, 0.05].",
            )
        num = float(value)
        if not (0.0 < num <= 0.05):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="optimizer.p_accept_scale must satisfy 0 < x <= 0.05.",
            )
        return num

    if key == "forecast.include_pipeline":
        if not isinstance(value, bool):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="forecast.include_pipeline must be a boolean.",
            )
        return value

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown rule key: {key}")


@router.get("/business-rules", response_model=BusinessRulesResponse)
def list_business_rules(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    _require_company(current_user)
    rows = {r.rule_key: r for r in db.query(BusinessRule).all()}
    items: list[BusinessRuleItem] = []

    for key, spec_ref in LOCKED_RULE_SPECS.items():
        row = rows.get(key)
        default_val = DEFAULT_BUSINESS_RULES[key]
        items.append(
            BusinessRuleItem(
                key=key,
                value=row.rule_value if row is not None else default_val,
                default=default_val,
                editable=False,
                source="locked",
                spec_reference=spec_ref,
                updated_by=row.updated_by if row is not None else None,
                updated_at=row.updated_at if row is not None else None,
            )
        )

    for key, meta in EDITABLE_ASSUMPTIONS.items():
        parent = meta["parent"]
        field = meta["field"]
        row = rows.get(parent)
        default_val = DEFAULT_BUSINESS_RULES[parent][field]
        val = (
            row.rule_value.get(field, default_val)
            if row is not None and isinstance(row.rule_value, dict)
            else default_val
        )
        items.append(
            BusinessRuleItem(
                key=key,
                value=val,
                default=default_val,
                editable=True,
                source="assumption",
                spec_reference=meta["spec"],
                updated_by=row.updated_by if row is not None else None,
                updated_at=row.updated_at if row is not None else None,
            )
        )

    for key, meta in READONLY_ASSUMPTIONS.items():
        parent = meta["parent"]
        field = meta["field"]
        if parent is None:
            row = rows.get(key)
            default_val = DEFAULT_BUSINESS_RULES.get(key)
            val = row.rule_value if row is not None else default_val
        else:
            row = rows.get(parent)
            default_val = DEFAULT_BUSINESS_RULES[parent][field]
            val = (
                row.rule_value.get(field, default_val)
                if row is not None and isinstance(row.rule_value, dict)
                else default_val
            )
        items.append(
            BusinessRuleItem(
                key=key,
                value=val,
                default=default_val,
                editable=False,
                source="assumption",
                spec_reference=meta["spec"],
                updated_by=row.updated_by if row is not None else None,
                updated_at=row.updated_at if row is not None else None,
            )
        )

    return BusinessRulesResponse(rules=items)


@router.put("/business-rules/{key}", response_model=BusinessRuleItem)
def update_business_rule(
    key: str,
    payload: BusinessRuleUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    _require_company(current_user)

    if key in LOCKED_RULE_SPECS or key in ("optimizer", "forecast"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Rule '{key}' is locked by business_rules.md and cannot be modified.",
        )
    if key in READONLY_ASSUMPTIONS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Rule '{key}' cannot be modified via this endpoint.",
        )
    if key not in EDITABLE_ASSUMPTIONS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown business rule key '{key}'.",
        )

    validated_val = _validate_assumption_value(key, payload.value)
    meta = EDITABLE_ASSUMPTIONS[key]
    parent_key = meta["parent"]
    field = meta["field"]

    existing_row = db.query(BusinessRule).filter(BusinessRule.rule_key == parent_key).first()
    base_dict = dict(DEFAULT_BUSINESS_RULES[parent_key])
    if existing_row is not None and isinstance(existing_row.rule_value, dict):
        base_dict.update(existing_row.rule_value)

    old_val = base_dict.get(field, DEFAULT_BUSINESS_RULES[parent_key][field])
    new_dict = {**base_dict, field: validated_val}

    now = datetime.now(timezone.utc)
    updated_row = set_business_rule(
        db=db,
        rule_key=parent_key,
        rule_value=new_dict,
        updated_by=current_user.username,
        description=payload.reason,
        commit=False,
    )
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="SETTINGS_RULE_CHANGED",
            entity_type="business_rule",
            entity_id=key,
            payload={
                "timestamp": now.isoformat(),
                "key": key,
                "old_value": old_val,
                "new_value": validated_val,
                "reason": payload.reason,
            },
        )
    )
    db.commit()
    db.refresh(updated_row)

    return BusinessRuleItem(
        key=key,
        value=validated_val,
        default=DEFAULT_BUSINESS_RULES[parent_key][field],
        editable=True,
        source="assumption",
        spec_reference=meta["spec"],
        updated_by=updated_row.updated_by,
        updated_at=updated_row.updated_at,
    )


@router.get("/audit-logs", response_model=AuditLogsResponse)
def list_audit_logs(
    action: Optional[str] = Query(default=None),
    user_id: Optional[int] = Query(default=None),
    from_dt: Optional[datetime] = Query(default=None, alias="from"),
    to_dt: Optional[datetime] = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    company_id = _require_company(current_user)

    base_q = (
        db.query(AuditLog, User.email)
        .join(User, AuditLog.user_id == User.id)
        .filter(User.company_id == company_id)
    )
    if action:
        base_q = base_q.filter(AuditLog.action == action)
    if user_id is not None:
        base_q = base_q.filter(AuditLog.user_id == user_id)
    if from_dt is not None:
        base_q = base_q.filter(AuditLog.created_at >= from_dt)
    if to_dt is not None:
        base_q = base_q.filter(AuditLog.created_at <= to_dt)

    total = base_q.count()
    rows = (
        base_q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    items = []
    for log, email in rows:
        pl = log.payload if isinstance(log.payload, dict) else {}
        old_st = pl.get("old_status", pl.get("old_value", pl.get("old_role")))
        new_st = pl.get("new_status", pl.get("new_value", pl.get("new_role")))
        items.append(
            AuditLogEntry(
                id=log.id,
                user_id=log.user_id,
                user_email=email,
                action=log.action,
                entity_type=log.entity_type,
                entity_id=log.entity_id,
                old_status=old_st,
                new_status=new_st,
                payload_summary=_summarize_payload(pl),
                created_at=log.created_at,
            )
        )

    return AuditLogsResponse(total=total, limit=limit, offset=offset, items=items)


@router.get("/system-info", response_model=SystemInfoResponse)
def get_system_info(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    company_id = _require_company(current_user)

    as_of = get_business_as_of_date(db)
    if getattr(settings, "BUSINESS_AS_OF_DATE", None) is not None:
        as_of_source = "env:BUSINESS_AS_OF_DATE"
    elif db.query(func.max(Invoice.invoice_date)).scalar() is not None:
        as_of_source = "data:max_invoice_date"
    else:
        as_of_source = "env:REFERENCE_DATE"

    ml_data = _load_ml_metrics()
    selected = ml_data.get("selected_model", "XGBoost")
    calib = ml_data.get("selected_calibration_method", "sigmoid")
    model_id = f"{selected}_{calib}" if calib else str(selected)
    test_block = (ml_data.get("test_metrics") or {}).get("XGBoost_calibrated") or {}

    invoice_count = (
        db.query(func.count(Invoice.invoice_id))
        .join(Supplier, Invoice.supplier_id == Supplier.supplier_id)
        .filter(Supplier.company_id == company_id)
        .scalar()
        or 0
    )
    open_invoice_count = (
        db.query(func.count(Invoice.invoice_id))
        .join(Supplier, Invoice.supplier_id == Supplier.supplier_id)
        .filter(Supplier.company_id == company_id, Invoice.invoice_status == "open")
        .scalar()
        or 0
    )
    buyer_count = (
        db.query(func.count(Buyer.buyer_id))
        .join(Supplier, Buyer.primary_supplier_id == Supplier.supplier_id)
        .filter(Supplier.company_id == company_id)
        .scalar()
        or 0
    )
    offer_status_rows = (
        db.query(DiscountOffer.status, func.count(DiscountOffer.offer_id))
        .join(Invoice, DiscountOffer.invoice_id == Invoice.invoice_id)
        .join(Supplier, Invoice.supplier_id == Supplier.supplier_id)
        .filter(Supplier.company_id == company_id)
        .group_by(DiscountOffer.status)
        .all()
    )
    offers_by_status = {st: int(cnt) for st, cnt in offer_status_rows}

    alembic_head: Optional[str] = None
    try:
        alembic_head = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
    except Exception:
        alembic_head = None

    return SystemInfoResponse(
        business_as_of_date=as_of,
        business_as_of_source=as_of_source,
        payment_model=PaymentModelInfo(
            model_id=model_id,
            version=str(ml_data.get("version") or MODEL_VERSION),
            threshold=float(ml_data.get("threshold") or DEFAULT_THRESHOLD),
            preliminary=True,
            metrics_label="preliminary (test split from docs/ml_metrics.json)",
            test_metrics={
                "roc_auc": test_block.get("roc_auc"),
                "brier": test_block.get("brier"),
                "recall": test_block.get("recall"),
            },
        ),
        forecast_model=ForecastModelInfo(
            model_version="forecast_v1+payment_risk_v1",
            accuracy_note=ACCURACY_NOTE,
        ),
        counts=SystemCountsInfo(
            invoices=int(invoice_count),
            open_invoices=int(open_invoice_count),
            buyers=int(buyer_count),
            discount_offers_by_status=offers_by_status,
        ),
        alembic_head=alembic_head,
        ai_models=AiModelsInfo(
            embedding_model=settings.EMBEDDING_MODEL,
            llm_model=settings.OPENAI_MODEL or "not configured",
        ),
        retrieval_mode=get_retrieval_mode(),
    )


@router.get("/users", response_model=SettingsUsersResponse)
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    company_id = _require_company(current_user)
    users = (
        db.query(User)
        .filter(User.company_id == company_id)
        .order_by(User.id.asc())
        .all()
    )
    return SettingsUsersResponse(users=[SettingsUserItem.model_validate(u) for u in users])


@router.put("/users/{user_id}/role", response_model=SettingsUserItem)
def update_user_role(
    user_id: int,
    payload: UserRoleUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    company_id = _require_company(current_user)

    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Admins cannot change their own role.",
        )

    target = (
        db.query(User)
        .filter(User.id == user_id, User.company_id == company_id)
        .first()
    )
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User {user_id} not found.",
        )

    old_role = target.role
    target.role = payload.role
    now = datetime.now(timezone.utc)
    db.add(target)
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="USER_ROLE_CHANGED",
            entity_type="user",
            entity_id=str(target.id),
            payload={
                "timestamp": now.isoformat(),
                "target_user_id": target.id,
                "target_email": target.email,
                "old_role": old_role,
                "new_role": payload.role,
                "reason": payload.reason,
            },
        )
    )
    db.commit()
    db.refresh(target)
    return SettingsUserItem.model_validate(target)


@router.post("/users", response_model=SettingsUserItem, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    company_id = _require_company(current_user)

    if db.query(User).filter(User.username == payload.username).first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{payload.username}' already exists.",
        )
    if payload.email and db.query(User).filter(User.email == payload.email).first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Email '{payload.email}' already exists.",
        )

    new_user = User(
        username=payload.username,
        email=payload.email,
        hashed_password=get_password_hash(payload.password),
        role=payload.role,
        company_id=company_id,
        is_active=True,
    )
    db.add(new_user)
    db.flush()

    now = datetime.now(timezone.utc)
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="USER_CREATED",
            entity_type="user",
            entity_id=str(new_user.id),
            payload={
                "timestamp": now.isoformat(),
                "target_user_id": new_user.id,
                "username": new_user.username,
                "email": new_user.email,
                "role": new_user.role,
            },
        )
    )
    db.commit()
    db.refresh(new_user)
    return SettingsUserItem.model_validate(new_user)


@router.delete("/users/{user_id}", response_model=SettingsUserItem)
def remove_user(
    user_id: int,
    reason: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    company_id = _require_company(current_user)

    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Admins cannot remove their own account.",
        )

    target = (
        db.query(User)
        .filter(User.id == user_id, User.company_id == company_id)
        .first()
    )
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User {user_id} not found.",
        )

    target.is_active = False
    now = datetime.now(timezone.utc)
    db.add(target)
    db.add(
        AuditLog(
            user_id=current_user.id,
            action="USER_REMOVED",
            entity_type="user",
            entity_id=str(target.id),
            payload={
                "timestamp": now.isoformat(),
                "target_user_id": target.id,
                "username": target.username,
                "email": target.email,
                "reason": (reason or "").strip() or "Removed by admin",
            },
        )
    )
    db.commit()
    db.refresh(target)
    return SettingsUserItem.model_validate(target)
