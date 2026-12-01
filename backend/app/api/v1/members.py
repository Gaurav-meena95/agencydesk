import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.database import get_db
from app.models.identity import MembershipRole
from app.schemas.auth import RequestContext
from app.schemas.member import MemberRemovalResponse
from app.services.member_service import remove_member

router = APIRouter(prefix="/members", tags=["members"])


# Remove a member from the current agency and unassign their open tasks.
@router.delete("/{user_id}", response_model=MemberRemovalResponse)
def remove_member_endpoint(
    user_id: uuid.UUID,
    ctx: RequestContext = Depends(require_roles(MembershipRole.AGENCY_ADMIN)),
    db: Session = Depends(get_db),
) -> MemberRemovalResponse:
    return remove_member(db=db, ctx=ctx, target_user_id=user_id)
