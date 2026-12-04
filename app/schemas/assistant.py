from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

ASSISTANT_DISCLAIMER = (
    "AI-generated explanation; the optimizer and policy documents are the source of truth"
)


class AssistantHistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=2000)


class AssistantChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: List[AssistantHistoryTurn] = Field(default_factory=list, max_length=6)

    @field_validator("message")
    @classmethod
    def message_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Message must not be blank.")
        return v.strip()


class AssistantCitation(BaseModel):
    document_name: str
    section: Optional[str] = None
    version: str
    snippet: str


class AssistantChatResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    answer: str
    intent: Literal["policy_qa", "explain_recommendation", "liquidity_status", "action_request"]
    refused: bool
    citations: List[AssistantCitation] = Field(default_factory=list)
    data_used: Optional[Dict[str, Any]] = None
    model_used: str
    retrieval_mode: Literal["reranked", "vector_only"]
    disclaimer: str = ASSISTANT_DISCLAIMER
