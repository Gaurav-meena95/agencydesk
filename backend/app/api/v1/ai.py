import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_context
from app.core.database import get_db
from app.core.rate_limit import enforce_ai_rate_limit
from app.models.ai import AIChatMessage, AIChatSession
from app.schemas.ai import AskRequest, AskResponse, ChatMessageResponse
from app.schemas.auth import RequestContext
from app.services.rag_service import ask_agencydesk

router = APIRouter(
    prefix="/ai",
    tags=["ai"],
    dependencies=[Depends(enforce_ai_rate_limit)],
)


# Ask AgencyDesk RAG endpoint (supports multi-turn follow-up via session_id).
@router.post("/ask", response_model=AskResponse)
def ask_endpoint(
    payload: AskRequest,
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> AskResponse:
    return ask_agencydesk(db=db, ctx=ctx, payload=payload)


# List messages in a chat session scoped strictly to (agency_id, user_id).
@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageResponse])
def list_session_messages_endpoint(
    session_id: uuid.UUID,
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[ChatMessageResponse]:
    session = db.scalar(
        select(AIChatSession).where(
            AIChatSession.id == session_id,
            AIChatSession.agency_id == ctx.agency_id,
            AIChatSession.user_id == ctx.user_id,
        )
    )
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat session not found",
        )
    rows = db.scalars(
        select(AIChatMessage)
        .where(
            AIChatMessage.agency_id == ctx.agency_id,
            AIChatMessage.session_id == session.id,
        )
        .order_by(AIChatMessage.created_at.asc(), AIChatMessage.id.asc())
    ).all()
    return [ChatMessageResponse.model_validate(r, from_attributes=True) for r in rows]
