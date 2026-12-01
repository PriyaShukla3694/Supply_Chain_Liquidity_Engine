from datetime import datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, require_roles
from app.core.business_rules import get_business_rule, set_business_rule
from app.models.audit_log import AuditLog
from app.models.business_rule import BusinessRule
from app.models.forecast import Forecast
from app.models.user import User
from app.schemas.forecast import (
    ACCURACY_NOTE,
    CashForecastResponse,
    ForecastDayPoint,
    ForecastHorizonSummary,
    ForecastOverrideRequest,
    ForecastOverrideResponse,
)
from app.services.forecast_service import (
    generate_cash_forecast,
    get_latest_forecasts,
    save_forecast,
)

router = APIRouter(prefix="/forecast", tags=["Cash Forecast"])


def _require_company(current_user: User) -> int:
    if current_user.company_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User is not associated with a company.",
        )
    return current_user.company_id


def _build_in_memory_horizons(result: dict, model_ver: str) -> list[ForecastHorizonSummary]:
    series = result["series"]
    min_buf = result["min_cash_buffer"]
    out: list[ForecastHorizonSummary] = []
    for h in (7, 30):
        pts = series[:h]
        exp_in = sum((p["expected_inflow"] for p in pts), Decimal("0.00"))
        exp_out = sum((p["expected_outflow"] for p in pts), Decimal("0.00"))
        net_val = exp_in - exp_out
        min_bal = min((p["cumulative_balance"] for p in pts), default=result["opening_balance"])
        gap = max(Decimal("0.00"), min_buf - min_bal)
        out.append(
            ForecastHorizonSummary(
                company_id=result["company_id"],
                forecast_date=result["as_of"],
                horizon_days=h,
                expected_inflow=exp_in,
                expected_outflow=exp_out,
                net=net_val,
                net_liquidity=net_val,
                min_balance=min_bal,
                liquidity_gap=gap,
                status=result["status"],
                model_version=model_ver,
            )
        )
    return out


def _attach_horizon_metrics(rows: list[Forecast], series: list) -> list[ForecastHorizonSummary]:
    out: list[ForecastHorizonSummary] = []
    for r in rows:
        item = ForecastHorizonSummary.model_validate(r)
        pts = series[: r.horizon_days]
        item.net = Decimal(str(r.net_liquidity))
        if pts:
            item.min_balance = min(
                Decimal(str(p["cumulative_balance"] if isinstance(p, dict) else p.cumulative_balance))
                for p in pts
            )
        out.append(item)
    return out


def _get_override_info(db: Session) -> tuple[bool, str | None, str | None]:
    val = get_business_rule(db, "forecast.urgency_override")
    if isinstance(val, str) and val.strip().upper() in ("URGENT", "WATCH", "HEALTHY"):
        rule_rec = (
            db.query(BusinessRule)
            .filter(BusinessRule.rule_key == "forecast.urgency_override")
            .first()
        )
        return True, val.strip().upper(), (rule_rec.description if rule_rec else None)
    return False, None, None


@router.get(
    "",
    response_model=CashForecastResponse,
    summary="Generate 30-Day Cash Forecast (In-Memory)",
    description="Generates a 30-day cash flow forecast for the authenticated user's company without persisting to the database.",
)
def get_forecast(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    company_id = _require_company(current_user)
    result = generate_cash_forecast(db=db, company_id=company_id)
    model_ver = "forecast_v1+payment_risk_v1" if result["model_used"] else "forecast_v1"
    ovr_active, ovr_val, ovr_reason = _get_override_info(db)
    fc_status = result["status"]
    eff_status = ovr_val if ovr_active and ovr_val else fc_status
    urg_src = "override" if ovr_active else "computed"
    return CashForecastResponse(
        **result,
        forecast_status=fc_status,
        effective_status=eff_status,
        model_version=model_ver,
        override_active=ovr_active,
        override_reason=ovr_reason,
        urgency_source=urg_src,
        horizons=_build_in_memory_horizons(result, model_ver),
        accuracy_note=ACCURACY_NOTE,
    )


@router.post(
    "/refresh",
    response_model=CashForecastResponse,
    summary="Generate & Persist 30-Day Cash Forecast",
    description="Generates a 30-day cash flow forecast and idempotently persists 7-day and 30-day rows. Restricted to admin and finance_manager.",
)
def refresh_forecast(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "finance_manager")),
):
    company_id = _require_company(current_user)
    result = generate_cash_forecast(db=db, company_id=company_id)
    rows = save_forecast(db=db, company_id=company_id, result=result)
    model_ver = rows[0].model_version or ("forecast_v1+payment_risk_v1" if result["model_used"] else "forecast_v1")
    ovr_active, ovr_val, ovr_reason = _get_override_info(db)
    fc_status = result["status"]
    eff_status = ovr_val if ovr_active and ovr_val else fc_status
    return CashForecastResponse(
        **result,
        forecast_status=fc_status,
        effective_status=eff_status,
        model_version=model_ver,
        override_active=ovr_active,
        override_reason=ovr_reason,
        urgency_source="override" if ovr_active else "persisted",
        horizons=_attach_horizon_metrics(rows, result["series"]),
        accuracy_note=ACCURACY_NOTE,
    )


@router.get(
    "/latest",
    response_model=CashForecastResponse,
    summary="Get Latest Persisted Cash Forecast",
    description="Returns the latest persisted 7-day and 30-day forecast rows and daily detail for the authenticated user's company.",
)
def get_latest_forecast(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    company_id = _require_company(current_user)
    rows = get_latest_forecasts(db=db, company_id=company_id)
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No persisted cash flow forecast found for this company.",
        )

    by_horizon = {r.horizon_days: r for r in rows}
    row_30 = by_horizon.get(30) or rows[0]
    row_7 = by_horizon.get(7) or rows[0]
    detail = row_30.detail or {}
    raw_series = detail.get("daily_series", [])
    series = [ForecastDayPoint(**pt) for pt in raw_series]
    min_bal = (
        min((pt.cumulative_balance for pt in series), default=Decimal("0.00"))
    )

    ovr_active, ovr_val, ovr_reason = _get_override_info(db)
    fc_status = row_30.status
    eff_status = ovr_val if ovr_active and ovr_val else fc_status

    return CashForecastResponse(
        company_id=company_id,
        as_of=row_30.forecast_date,
        opening_balance=Decimal(str(detail.get("opening_balance", "0.00"))),
        min_cash_buffer=Decimal(str(detail.get("min_cash_buffer", "0.00"))),
        buffer_gap=Decimal(str(detail.get("buffer_gap", "0.00"))),
        avg_late_days=int(detail.get("avg_late_days", 0)),
        daily_outflow=Decimal(str(detail.get("daily_outflow", "0.00"))),
        include_pipeline=bool(detail.get("include_pipeline", True)),
        net_7d=Decimal(str(row_7.net_liquidity)),
        net_30d=Decimal(str(row_30.net_liquidity)),
        min_balance_30d=min_bal,
        status=fc_status,
        forecast_status=fc_status,
        effective_status=eff_status,
        model_used=bool(detail.get("model_used", False)),
        model_version=row_30.model_version or "forecast_v1",
        override_active=ovr_active,
        override_reason=ovr_reason,
        urgency_source="override" if ovr_active else "persisted",
        assumptions=list(detail.get("assumptions", [])),
        series=series,
        horizons=_attach_horizon_metrics(rows, series),
        accuracy_note=ACCURACY_NOTE,
    )


@router.put(
    "/override",
    response_model=ForecastOverrideResponse,
    summary="Set or Clear Manual Liquidity Urgency Override",
    description="Admin-only endpoint to set/clear forecast.urgency_override and write an AuditLog entry.",
)
def set_forecast_override(
    payload: ForecastOverrideRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
):
    _require_company(current_user)
    old_val = get_business_rule(db, "forecast.urgency_override")
    new_val = payload.urgency_override

    set_business_rule(
        db=db,
        rule_key="forecast.urgency_override",
        rule_value=new_val,
        updated_by=current_user.username,
        description=payload.reason,
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    audit = AuditLog(
        user_id=current_user.id,
        action="FORECAST_URGENCY_OVERRIDE",
        entity_type="business_rule",
        entity_id="forecast.urgency_override",
        payload={
            "old_value": old_val,
            "new_value": new_val,
            "reason": payload.reason,
            "timestamp": now_iso,
        },
    )
    db.add(audit)
    db.commit()

    return ForecastOverrideResponse(
        urgency_override=new_val,
        override_active=new_val is not None,
        reason=payload.reason,
        updated_by=current_user.username,
    )
