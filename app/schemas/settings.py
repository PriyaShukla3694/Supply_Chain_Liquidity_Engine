from datetime import date, datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BusinessRuleItem(BaseModel):
    key: str
    value: Any
    default: Any
    editable: bool
    source: Literal["locked", "assumption"]
    spec_reference: str
    updated_by: Optional[str] = None
    updated_at: Optional[datetime] = None


class BusinessRulesResponse(BaseModel):
    rules: List[BusinessRuleItem]


class BusinessRuleUpdateRequest(BaseModel):
    value: Any
    reason: str = Field(..., min_length=1)

    @field_validator("reason")
    @classmethod
    def reason_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Reason is required")
        return v.strip()


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=100)
    email: Optional[str] = Field(None, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    role: Literal["admin", "finance_manager", "analyst"] = "analyst"

    @field_validator("username")
    @classmethod
    def username_not_blank(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Username must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def clean_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class AuditLogEntry(BaseModel):
    id: int
    user_id: Optional[int] = None
    user_email: Optional[str] = None
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    old_status: Optional[Any] = None
    new_status: Optional[Any] = None
    payload_summary: str
    created_at: datetime


class AuditLogsResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: List[AuditLogEntry]


class PaymentModelInfo(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    model_id: str
    version: str
    threshold: float
    preliminary: bool = True
    metrics_label: str
    test_metrics: Dict[str, Optional[float]]


class ForecastModelInfo(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    model_version: str
    accuracy_note: str


class SystemCountsInfo(BaseModel):
    invoices: int
    open_invoices: int
    buyers: int
    discount_offers_by_status: Dict[str, int]


class AiModelsInfo(BaseModel):
    embedding_model: str
    llm_model: str


class SystemInfoResponse(BaseModel):
    business_as_of_date: date
    business_as_of_source: str
    payment_model: PaymentModelInfo
    forecast_model: ForecastModelInfo
    counts: SystemCountsInfo
    alembic_head: Optional[str] = None
    ai_models: AiModelsInfo
    retrieval_mode: Literal["reranked", "vector_only"] = "reranked"


class SettingsUserItem(BaseModel):
    id: int
    username: str
    email: Optional[str] = None
    role: str
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SettingsUsersResponse(BaseModel):
    users: List[SettingsUserItem]


class UserRoleUpdateRequest(BaseModel):
    role: Literal["admin", "finance_manager", "analyst"]
    reason: str = Field(..., min_length=1)

    @field_validator("reason")
    @classmethod
    def reason_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Reason is required")
        return v.strip()


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=100)
    email: Optional[str] = Field(None, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    role: Literal["admin", "finance_manager", "analyst"] = "analyst"

    @field_validator("username")
    @classmethod
    def username_not_blank(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Username must be at least 2 characters.")
        return cleaned

    @field_validator("email")
    @classmethod
    def clean_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None
