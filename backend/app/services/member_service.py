import uuid

from fastapi import HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.models.identity import Membership
from app.models.work import ProjectMember, Task, TaskStatus
from app.schemas.auth import RequestContext
from app.schemas.member import MemberRemovalResponse


# Deactivate a member within the current agency and unassign their open tasks.
def remove_member(
    db: Session,
    ctx: RequestContext,
    target_user_id: uuid.UUID,
) -> MemberRemovalResponse:
    if target_user_id == ctx.user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot remove yourself from the agency",
        )

    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == target_user_id,
            Membership.agency_id == ctx.agency_id,
            Membership.is_active.is_(True),
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active member not found in this agency",
        )

    # 1. Soft-deactivate membership so get_current_context blocks any active JWTs immediately.
    membership.is_active = False

    # 2. Remove project assignments in this agency only.
    db.execute(
        delete(ProjectMember).where(
            ProjectMember.agency_id == ctx.agency_id,
            ProjectMember.user_id == target_user_id,
        )
    )

    # 3. Unassign open tasks while preserving completed task history and other agencies.
    result = db.execute(
        update(Task)
        .where(
            Task.agency_id == ctx.agency_id,
            Task.assignee_id == target_user_id,
            Task.status != TaskStatus.DONE,
        )
        .values(assignee_id=None)
    )
    unassigned_count = result.rowcount or 0

    db.commit()
    return MemberRemovalResponse(
        user_id=target_user_id,
        agency_id=ctx.agency_id,
        unassigned_tasks_count=unassigned_count,
    )
