import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_context, require_roles
from app.core.database import get_db
from app.models.identity import MembershipRole
from app.models.work import TaskPriority, TaskStatus
from app.schemas.auth import RequestContext
from app.schemas.task import (
    CommentCreateRequest,
    CommentResponse,
    TaskCreateRequest,
    TaskResponse,
    TaskUpdateRequest,
)
from app.services.ingestion_service import ingest_comment_bg, ingest_task_bg
from app.services.task_service import (
    create_comment,
    create_task,
    get_task_or_404,
    list_comments,
    list_tasks,
    update_task,
)

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task_endpoint(
    payload: TaskCreateRequest,
    background_tasks: BackgroundTasks,
    ctx: RequestContext = Depends(
        require_roles(MembershipRole.AGENCY_ADMIN, MembershipRole.AGENCY_MEMBER)
    ),
    db: Session = Depends(get_db),
) -> TaskResponse:
    task = create_task(db=db, ctx=ctx, payload=payload)
    background_tasks.add_task(ingest_task_bg, task.id, ctx.user_id)
    return TaskResponse.model_validate(task, from_attributes=True)


@router.get("", response_model=list[TaskResponse])
def list_tasks_endpoint(
    project_id: uuid.UUID | None = Query(default=None),
    status_filter: TaskStatus | None = Query(default=None, alias="status"),
    priority: TaskPriority | None = Query(default=None),
    q: str | None = Query(default=None),
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[TaskResponse]:
    tasks = list_tasks(
        db=db,
        ctx=ctx,
        project_id=project_id,
        task_status=status_filter,
        priority=priority,
        q=q,
    )
    return [TaskResponse.model_validate(t, from_attributes=True) for t in tasks]


@router.get("/{task_id}", response_model=TaskResponse)
def get_task_endpoint(
    task_id: uuid.UUID,
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> TaskResponse:
    task = get_task_or_404(db=db, ctx=ctx, task_id=task_id)
    return TaskResponse.model_validate(task, from_attributes=True)


@router.patch("/{task_id}", response_model=TaskResponse)
def update_task_endpoint(
    task_id: uuid.UUID,
    payload: TaskUpdateRequest,
    background_tasks: BackgroundTasks,
    ctx: RequestContext = Depends(
        require_roles(MembershipRole.AGENCY_ADMIN, MembershipRole.AGENCY_MEMBER)
    ),
    db: Session = Depends(get_db),
) -> TaskResponse:
    task = update_task(db=db, ctx=ctx, task_id=task_id, payload=payload)
    background_tasks.add_task(ingest_task_bg, task.id, ctx.user_id)
    return TaskResponse.model_validate(task, from_attributes=True)


@router.post(
    "/{task_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_comment_endpoint(
    task_id: uuid.UUID,
    payload: CommentCreateRequest,
    background_tasks: BackgroundTasks,
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> CommentResponse:
    comment = create_comment(db=db, ctx=ctx, task_id=task_id, payload=payload)
    background_tasks.add_task(ingest_comment_bg, comment.id, ctx.user_id)
    return CommentResponse.model_validate(comment, from_attributes=True)


@router.get("/{task_id}/comments", response_model=list[CommentResponse])
def list_comments_endpoint(
    task_id: uuid.UUID,
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[CommentResponse]:
    comments = list_comments(db=db, ctx=ctx, task_id=task_id)
    return [CommentResponse.model_validate(c, from_attributes=True) for c in comments]
