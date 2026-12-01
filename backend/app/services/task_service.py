import uuid

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.identity import Membership, MembershipRole
from app.models.work import (
    Comment,
    Task,
    TaskPriority,
    TaskStatus,
    VisibilityLevel,
)
from app.repositories.visibility import visible_comments_stmt, visible_tasks_stmt
from app.schemas.auth import RequestContext
from app.schemas.task import (
    CommentCreateRequest,
    TaskCreateRequest,
    TaskUpdateRequest,
)
from app.services.project_service import get_project_or_404


# Verify an assignee is an active staff member within the current agency.
def _validate_staff_assignee(
    db: Session,
    agency_id: uuid.UUID,
    assignee_id: uuid.UUID,
) -> None:
    membership = db.scalar(
        select(Membership).where(
            Membership.agency_id == agency_id,
            Membership.user_id == assignee_id,
            Membership.is_active.is_(True),
            Membership.role.in_(
                (MembershipRole.AGENCY_ADMIN, MembershipRole.AGENCY_MEMBER)
            ),
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assignee not found as an active staff member in this agency",
        )


# Fetch a single visible task or return 404.
def get_task_or_404(
    db: Session,
    ctx: RequestContext,
    task_id: uuid.UUID,
) -> Task:
    task = db.scalar(visible_tasks_stmt(ctx).where(Task.id == task_id))
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found",
        )
    return task


# Create a task in a project visible to the caller.
def create_task(
    db: Session,
    ctx: RequestContext,
    payload: TaskCreateRequest,
) -> Task:
    get_project_or_404(db=db, ctx=ctx, project_id=payload.project_id)

    if payload.assignee_id is not None:
        _validate_staff_assignee(
            db=db, agency_id=ctx.agency_id, assignee_id=payload.assignee_id
        )

    task = Task(
        agency_id=ctx.agency_id,
        project_id=payload.project_id,
        title=payload.title.strip(),
        description=payload.description,
        status=payload.status,
        priority=payload.priority,
        visibility=payload.visibility,
        assignee_id=payload.assignee_id,
        due_date=payload.due_date,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


# List, filter, and search tasks strictly through the shared visibility policy.
def list_tasks(
    db: Session,
    ctx: RequestContext,
    project_id: uuid.UUID | None = None,
    task_status: TaskStatus | None = None,
    priority: TaskPriority | None = None,
    q: str | None = None,
) -> list[Task]:
    stmt = visible_tasks_stmt(ctx, project_id=project_id)

    if task_status is not None:
        stmt = stmt.where(Task.status == task_status)
    if priority is not None:
        stmt = stmt.where(Task.priority == priority)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Task.title.ilike(pattern), Task.description.ilike(pattern))
        )

    stmt = stmt.order_by(Task.created_at.asc(), Task.id.asc())
    return list(db.scalars(stmt).all())


# Update a task's fields (staff only); enforces same-agency assignee validity.
def update_task(
    db: Session,
    ctx: RequestContext,
    task_id: uuid.UUID,
    payload: TaskUpdateRequest,
) -> Task:
    task = get_task_or_404(db=db, ctx=ctx, task_id=task_id)
    updates = payload.model_dump(exclude_unset=True)

    if "assignee_id" in updates and updates["assignee_id"] is not None:
        _validate_staff_assignee(
            db=db, agency_id=ctx.agency_id, assignee_id=updates["assignee_id"]
        )

    if "title" in updates and updates["title"] is not None:
        updates["title"] = updates["title"].strip()

    for field, value in updates.items():
        setattr(task, field, value)

    db.commit()
    db.refresh(task)
    return task


# Add a comment to a visible task; client_user comments are always client_visible.
def create_comment(
    db: Session,
    ctx: RequestContext,
    task_id: uuid.UUID,
    payload: CommentCreateRequest,
) -> Comment:
    get_task_or_404(db=db, ctx=ctx, task_id=task_id)

    visibility = (
        VisibilityLevel.CLIENT_VISIBLE
        if ctx.role == MembershipRole.CLIENT_USER
        else payload.visibility
    )

    comment = Comment(
        agency_id=ctx.agency_id,
        task_id=task_id,
        author_id=ctx.user_id,
        body=payload.body.strip(),
        visibility=visibility,
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return comment


# List comments on a visible task using the shared visibility policy.
def list_comments(
    db: Session,
    ctx: RequestContext,
    task_id: uuid.UUID,
) -> list[Comment]:
    get_task_or_404(db=db, ctx=ctx, task_id=task_id)
    stmt = visible_comments_stmt(ctx, task_id=task_id).order_by(
        Comment.created_at.asc(), Comment.id.asc()
    )
    return list(db.scalars(stmt).all())
