import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File as FastAPIFile, Form, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_context, require_roles
from app.core.database import get_db
from app.models.identity import MembershipRole
from app.models.work import VisibilityLevel
from app.schemas.auth import RequestContext
from app.schemas.collaboration import (
    FileApprovalRequest,
    FileResponse,
    ProjectDashboardItem,
    TimeEntryCreateRequest,
    TimeEntryResponse,
)
from app.services.collaboration_service import (
    create_time_entry,
    get_dashboard_summary,
    list_task_files,
    list_time_entries,
    update_file_approval,
    upload_task_file,
)
from app.services.ingestion_service import ingest_file_bg

router = APIRouter(tags=["collaboration"])


@router.post(
    "/tasks/{task_id}/time-entries",
    response_model=TimeEntryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_time_entry_endpoint(
    task_id: uuid.UUID,
    payload: TimeEntryCreateRequest,
    ctx: RequestContext = Depends(
        require_roles(MembershipRole.AGENCY_ADMIN, MembershipRole.AGENCY_MEMBER)
    ),
    db: Session = Depends(get_db),
) -> TimeEntryResponse:
    entry = create_time_entry(db=db, ctx=ctx, task_id=task_id, payload=payload)
    return TimeEntryResponse.model_validate(entry, from_attributes=True)


@router.get("/tasks/{task_id}/time-entries", response_model=list[TimeEntryResponse])
def list_time_entries_endpoint(
    task_id: uuid.UUID,
    ctx: RequestContext = Depends(
        require_roles(MembershipRole.AGENCY_ADMIN, MembershipRole.AGENCY_MEMBER)
    ),
    db: Session = Depends(get_db),
) -> list[TimeEntryResponse]:
    entries = list_time_entries(db=db, ctx=ctx, task_id=task_id)
    return [TimeEntryResponse.model_validate(e, from_attributes=True) for e in entries]


@router.post(
    "/tasks/{task_id}/files",
    response_model=FileResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_file_endpoint(
    task_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile = FastAPIFile(...),
    visibility: VisibilityLevel = Form(VisibilityLevel.INTERNAL),
    ctx: RequestContext = Depends(
        require_roles(MembershipRole.AGENCY_ADMIN, MembershipRole.AGENCY_MEMBER)
    ),
    db: Session = Depends(get_db),
) -> FileResponse:
    record = upload_task_file(
        db=db, ctx=ctx, task_id=task_id, upload=file, visibility=visibility
    )
    background_tasks.add_task(ingest_file_bg, record.id, ctx.user_id)
    return FileResponse.model_validate(record, from_attributes=True)


@router.get("/tasks/{task_id}/files", response_model=list[FileResponse])
def list_files_endpoint(
    task_id: uuid.UUID,
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[FileResponse]:
    records = list_task_files(db=db, ctx=ctx, task_id=task_id)
    return [FileResponse.model_validate(r, from_attributes=True) for r in records]


@router.patch("/files/{file_id}/approval", response_model=FileResponse)
def approve_file_endpoint(
    file_id: uuid.UUID,
    payload: FileApprovalRequest,
    ctx: RequestContext = Depends(require_roles(MembershipRole.CLIENT_USER)),
    db: Session = Depends(get_db),
) -> FileResponse:
    record = update_file_approval(db=db, ctx=ctx, file_id=file_id, payload=payload)
    return FileResponse.model_validate(record, from_attributes=True)


@router.get("/dashboard", response_model=list[ProjectDashboardItem])
def dashboard_endpoint(
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[ProjectDashboardItem]:
    return get_dashboard_summary(db=db, ctx=ctx)
