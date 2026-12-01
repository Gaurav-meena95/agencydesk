import uuid

from sqlalchemy import Select, exists, select

from app.models.identity import MembershipRole
from app.models.work import (
    Comment,
    File,
    Project,
    ProjectMember,
    Task,
    VisibilityLevel,
)
from app.schemas.auth import RequestContext


# Build base query for projects visible to the current RequestContext.
def visible_projects_stmt(ctx: RequestContext) -> Select[tuple[Project]]:
    stmt = select(Project).where(Project.agency_id == ctx.agency_id)

    if ctx.role == MembershipRole.AGENCY_ADMIN:
        return stmt

    if ctx.role == MembershipRole.AGENCY_MEMBER:
        assigned = exists(
            select(ProjectMember.project_id).where(
                ProjectMember.agency_id == ctx.agency_id,
                ProjectMember.project_id == Project.id,
                ProjectMember.user_id == ctx.user_id,
            )
        )
        return stmt.where(assigned)

    # client_user: strictly scoped to their own client_id within the agency.
    return stmt.where(Project.client_id == ctx.client_id)


# Build base query for tasks visible to the current RequestContext.
def visible_tasks_stmt(
    ctx: RequestContext,
    project_id: uuid.UUID | None = None,
) -> Select[tuple[Task]]:
    visible_project_ids = visible_projects_stmt(ctx).with_only_columns(Project.id)
    stmt = select(Task).where(
        Task.agency_id == ctx.agency_id,
        Task.project_id.in_(visible_project_ids),
    )

    if project_id is not None:
        stmt = stmt.where(Task.project_id == project_id)

    if ctx.role == MembershipRole.CLIENT_USER:
        stmt = stmt.where(Task.visibility == VisibilityLevel.CLIENT_VISIBLE)

    return stmt


# Build base query for comments visible to the current RequestContext.
def visible_comments_stmt(
    ctx: RequestContext,
    task_id: uuid.UUID | None = None,
) -> Select[tuple[Comment]]:
    visible_task_ids = visible_tasks_stmt(ctx).with_only_columns(Task.id)
    stmt = select(Comment).where(
        Comment.agency_id == ctx.agency_id,
        Comment.task_id.in_(visible_task_ids),
    )

    if task_id is not None:
        stmt = stmt.where(Comment.task_id == task_id)

    if ctx.role == MembershipRole.CLIENT_USER:
        stmt = stmt.where(Comment.visibility == VisibilityLevel.CLIENT_VISIBLE)

    return stmt


# Build base query for files visible to the current RequestContext.
def visible_files_stmt(
    ctx: RequestContext,
    task_id: uuid.UUID | None = None,
) -> Select[tuple[File]]:
    visible_task_ids = visible_tasks_stmt(ctx).with_only_columns(Task.id)
    stmt = select(File).where(
        File.agency_id == ctx.agency_id,
        File.task_id.in_(visible_task_ids),
    )

    if task_id is not None:
        stmt = stmt.where(File.task_id == task_id)

    if ctx.role == MembershipRole.CLIENT_USER:
        stmt = stmt.where(File.visibility == VisibilityLevel.CLIENT_VISIBLE)

    return stmt
