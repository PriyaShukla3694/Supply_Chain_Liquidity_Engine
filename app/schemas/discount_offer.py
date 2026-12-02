from datetime import date
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DiscountOfferCreate(BaseModel):
    """Payload required to create a discount offer."""

    invoice_id: int
    buyer_id: str

    model_config = ConfigDict(from_attributes=True)


class DiscountOfferReject(BaseModel):
    """Optional payload when rejecting a discount offer."""

    reason: Optional[str] = None


class DiscountRecommendationReject(BaseModel):
    """Payload required to reject a discount recommendation directly."""

    invoice_id: int
    buyer_id: str
    reason: str = Field(..., min_length=1)

    @field_validator("reason")
    @classmethod
    def reason_must_not_be_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Reason is required")
        return v.strip()


class DiscountOfferResponse(BaseModel):
    """Response schema for a persisted discount offer."""

    offer_id: str
    invoice_id: int
    buyer_id: str
    offer_date: date
    deadline_date: date
    invoice_amount: Decimal
    offered_rate_pct: Decimal
    discount_amount: Decimal
    net_payable_if_accepted: Decimal
    days_accelerated: int
    status: str
    recommended_by: str
    requires_approval: bool
    recommendation_payload: Optional[dict] = None

    model_config = ConfigDict(from_attributes=True)
