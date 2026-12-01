from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

ACCURACY_NOTE = (
    "Payment-timing model validated in-sample on 2013-2015 back-test; "
    "7-day status beat naive baselines (62.6% vs ~50%); "
    "30-day/WATCH indicative only."
)


class ForecastDayPoint(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    date: date
    open_invoice_inflow: Optional[Decimal] = None
    pipeline_inflow: Optional[Decimal] = None
    expected_inflow: Decimal
    expected_outflow: Decimal
    net: Decimal
    cumulative_balance: Decimal


class ForecastHorizonSummary(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    id: Optional[int] = None
    company_id: Optional[int] = None
    forecast_date: Optional[date] = None
    horizon_days: int
    expected_inflow: Decimal
    expected_outflow: Decimal
    net: Optional[Decimal] = None
    net_liquidity: Decimal
    min_balance: Optional[Decimal] = None
    liquidity_gap: Decimal
    status: str
    confidence_score: Optional[float] = None
    model_version: Optional[str] = None
    created_at: Optional[datetime] = None


class CashForecastResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), from_attributes=True)

    company_id: int
    as_of: date
    opening_balance: Decimal
    min_cash_buffer: Decimal
    buffer_gap: Decimal
    avg_late_days: int
    daily_outflow: Decimal
    include_pipeline: bool = True
    net_7d: Decimal
    net_30d: Decimal
    min_balance_30d: Decimal
    status: str
    forecast_status: str = "HEALTHY"
    effective_status: str = "HEALTHY"
    model_used: bool
    model_version: str = "forecast_v1"
    override_active: bool = False
    override_reason: Optional[str] = None
    urgency_source: str = "computed"
    assumptions: List[str]
    series: List[ForecastDayPoint]
    horizons: Optional[List[ForecastHorizonSummary]] = None
    accuracy_note: str = ACCURACY_NOTE


class ForecastOverrideRequest(BaseModel):
    urgency_override: Optional[Literal["URGENT", "WATCH", "HEALTHY"]] = None
    reason: str = Field(..., min_length=1)


class ForecastOverrideResponse(BaseModel):
    urgency_override: Optional[str] = None
    override_active: bool
    reason: str
    updated_by: str
