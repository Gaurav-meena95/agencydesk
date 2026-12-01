from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.database import get_db
from app.models.identity import MembershipRole
from app.schemas.auth import RequestContext
from app.schemas.invite import (
    InviteAcceptRequest,
    InviteAcceptResponse,
    InviteCreateRequest,
    InviteResponse,
)
from app.services.invite_service import accept_invite, create_or_resend_invite

router = APIRouter(prefix="/invites", tags=["invites"])


# Create or resend an agency invite; restricted to agency_admin.
@router.post("", response_model=InviteResponse, status_code=status.HTTP_201_CREATED)
def create_invite_endpoint(
    payload: InviteCreateRequest,
    ctx: RequestContext = Depends(require_roles(MembershipRole.AGENCY_ADMIN)),
    db: Session = Depends(get_db),
) -> InviteResponse:
    invite = create_or_resend_invite(db=db, ctx=ctx, payload=payload)
    return InviteResponse(
        id=invite.id,
        agency_id=invite.agency_id,
        email=invite.email,
        role=invite.role,
        client_id=invite.client_id,
        token=invite.token,
        status=invite.status,
        expires_at=invite.expires_at,
    )


# Accept an invite token and create/link the user's agency membership.
@router.post("/accept", response_model=InviteAcceptResponse)
def accept_invite_endpoint(
    payload: InviteAcceptRequest,
    db: Session = Depends(get_db),
) -> InviteAcceptResponse:
    return accept_invite(db=db, payload=payload)