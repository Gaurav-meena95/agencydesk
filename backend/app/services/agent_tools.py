from datetime import date
import uuid

from fastapi import HTTPException, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.models.identity import MembershipRole
from app.models.work import TaskPriority, TaskStatus, VisibilityLevel
from app.schemas.auth import RequestContext
from app.schemas.collaboration import TimeEntryCreateRequest
from app.schemas.task import (
    CommentCreateRequest,
    TaskCreateRequest,
    TaskUpdateRequest,
)
from app.services.collaboration_service import (
    create_time_entry,
    get_dashboard_summary,
)
from app.services.task_service import (
    create_comment,
    create_task,
    list_tasks,
    update_task,
)

READ_TOOLS = frozenset({"search_tasks", "get_project_summary"})
WRITE_TOOLS = frozenset({"create_task", "update_task", "log_time", "add_comment"})


class SearchTasksInput(BaseModel):
    project_id: uuid.UUID | None = None
    q: str | None = None
    status: TaskStatus | None = None


class GetProjectSummaryInput(BaseModel):
    project_id: uuid.UUID | None = None


class CreateTaskInput(BaseModel):
    project_id: uuid.UUID
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    visibility: VisibilityLevel = VisibilityLevel.INTERNAL


class UpdateTaskInput(BaseModel):
    task_id: uuid.UUID
    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    title: str | None = None


class LogTimeInput(BaseModel):
    task_id: uuid.UUID
    duration_minutes: int = Field(gt=0)
    note: str | None = None
    logged_date: date | None = None


class AddCommentInput(BaseModel):
    task_id: uuid.UUID
    body: str = Field(min_length=1)
    visibility: VisibilityLevel = VisibilityLevel.CLIENT_VISIBLE


# Execute a single typed agent tool through the Part 1 service layer using ctx.
def execute_tool(
    db: Session,
    ctx: RequestContext,
    tool_name: str,
    raw_args: dict,
) -> dict:
    try:
        if tool_name == "search_tasks":
            args = SearchTasksInput.model_validate(raw_args)
            tasks = list_tasks(
                db=db,
                ctx=ctx,
                project_id=args.project_id,
                task_status=args.status,
                q=args.q,
            )
            return {
                "count": len(tasks),
                "tasks": [
                    {"id": str(t.id), "title": t.title, "status": t.status.value}
                    for t in tasks[:10]
                ],
            }

        if tool_name == "get_project_summary":
            args = GetProjectSummaryInput.model_validate(raw_args)
            summary = get_dashboard_summary(db=db, ctx=ctx)
            if args.project_id is not None:
                summary = [s for s in summary if s.project_id == args.project_id]
            return {"projects": [s.model_dump(mode="json") for s in summary]}

        if tool_name == "create_task":
            if ctx.role == MembershipRole.CLIENT_USER:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Clients cannot create tasks",
                )
            args = CreateTaskInput.model_validate(raw_args)
            task = create_task(
                db=db,
                ctx=ctx,
                payload=TaskCreateRequest(
                    project_id=args.project_id,
                    title=args.title,
                    description=args.description,
                    priority=args.priority,
                    visibility=args.visibility,
                ),
            )
            return {"task_id": str(task.id), "title": task.title}

        if tool_name == "update_task":
            if ctx.role == MembershipRole.CLIENT_USER:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Clients cannot update task status or fields",
                )
            args = UpdateTaskInput.model_validate(raw_args)
            task = update_task(
                db=db,
                ctx=ctx,
                task_id=args.task_id,
                payload=TaskUpdateRequest(
                    status=args.status,
                    priority=args.priority,
                    title=args.title,
                ),
            )
            return {"task_id": str(task.id), "status": task.status.value}

        if tool_name == "log_time":
            if ctx.role == MembershipRole.CLIENT_USER:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Clients cannot log time",
                )
            args = LogTimeInput.model_validate(raw_args)
            entry = create_time_entry(
                db=db,
                ctx=ctx,
                task_id=args.task_id,
                payload=TimeEntryCreateRequest(
                    duration_minutes=args.duration_minutes,
                    note=args.note,
                    logged_date=args.logged_date or date.today(),
                ),
            )
            return {"time_entry_id": str(entry.id), "minutes": entry.duration_minutes}

        if tool_name == "add_comment":
            args = AddCommentInput.model_validate(raw_args)
            comment = create_comment(
                db=db,
                ctx=ctx,
                task_id=args.task_id,
                payload=CommentCreateRequest(
                    body=args.body,
                    visibility=args.visibility,
                ),
            )
            return {
                "comment_id": str(comment.id),
                "visibility": comment.visibility.value,
            }

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown tool: {tool_name}",
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid tool arguments for {tool_name}: {exc.errors()}",
        ) from exc
