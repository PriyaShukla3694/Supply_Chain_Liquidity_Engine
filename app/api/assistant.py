from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_roles
from app.models.user import User
from app.schemas.assistant import AssistantChatRequest, AssistantChatResponse
from app.services.assistant_service import handle_assistant_chat

router = APIRouter(prefix="/assistant", tags=["Assistant"])


@router.post(
    "/chat",
    response_model=AssistantChatResponse,
    summary="Chat with Policy & Liquidity Assistant",
    description=(
        "Deterministic intent-routed assistant supporting policy Q&A (all authenticated roles) "
        "and recommendation/liquidity explanations (admin and finance_manager only)."
    ),
)
async def assistant_chat(
    payload: AssistantChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "finance_manager", "analyst")),
):
    return await handle_assistant_chat(
        db=db,
        user=current_user,
        message=payload.message,
        history=payload.history,
    )
