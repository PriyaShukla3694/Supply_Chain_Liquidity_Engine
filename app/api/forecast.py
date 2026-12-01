from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, require_roles
from app.models.forecast import Forecast
from app.models.user import User
from app.schemas.forecast import (
    ACCURACY_NOTE,
    CashForecastResponse,
    ForecastDayPoint,
    ForecastHorizonSummary,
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
    return CashForecastResponse(
        **result,
        model_version=model_ver,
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
    return CashForecastResponse(
        **result,
        model_version=model_ver,
        horizons=[ForecastHorizonSummary.model_validate(r) for r in rows],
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
        status=row_30.status,
        model_used=bool(detail.get("model_used", False)),
        model_version=row_30.model_version or "forecast_v1",
        assumptions=list(detail.get("assumptions", [])),
        series=series,
        horizons=[ForecastHorizonSummary.model_validate(r) for r in rows],
        accuracy_note=ACCURACY_NOTE,
    )
