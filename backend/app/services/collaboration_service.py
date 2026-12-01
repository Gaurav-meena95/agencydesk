from pathlib import Path
import uuid

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.work import (
    File,
    FileApprovalStatus,
    Project,
    Task,
    TaskStatus,
    TimeEntry,
    VisibilityLevel,
)
from app.repositories.visibility import (
    visible_files_stmt,
    visible_projects_stmt,
    visible_tasks_stmt,
)
from app.schemas.auth import RequestContext
from app.schemas.collaboration import (
    FileApprovalRequest,
    ProjectDashboardItem,
    TimeEntryCreateRequest,
)
from app.services.task_service import get_task_or_404

STORAGE_ROOT = Path(__file__).resolve().parents[3] / "storage"


# Log time against a visible task (staff only).
def create_time_entry(
    db: Session,
    ctx: RequestContext,
    task_id: uuid.UUID,
    payload: TimeEntryCreateRequest,
) -> TimeEntry:
    get_task_or_404(db=db, ctx=ctx, task_id=task_id)

    entry = TimeEntry(
        agency_id=ctx.agency_id,
        task_id=task_id,
        user_id=ctx.user_id,
        duration_minutes=payload.duration_minutes,
        note=payload.note,
        logged_date=payload.logged_date,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


# List time entries for a visible task.
def list_time_entries(
    db: Session,
    ctx: RequestContext,
    task_id: uuid.UUID,
) -> list[TimeEntry]:
    get_task_or_404(db=db, ctx=ctx, task_id=task_id)
    stmt = (
        select(TimeEntry)
        .where(
            TimeEntry.agency_id == ctx.agency_id,
            TimeEntry.task_id == task_id,
        )
        .order_by(TimeEntry.logged_date.asc(), TimeEntry.id.asc())
    )
    return list(db.scalars(stmt).all())


# Save an uploaded file to disk and record metadata on a visible task.
def upload_task_file(
    db: Session,
    ctx: RequestContext,
    task_id: uuid.UUID,
    upload: UploadFile,
    visibility: VisibilityLevel,
) -> File:
    get_task_or_404(db=db, ctx=ctx, task_id=task_id)

    original_name = Path(upload.filename or "attachment").name
    dest_dir = STORAGE_ROOT / str(ctx.agency_id) / str(task_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / f"{uuid.uuid4()}_{original_name}"

    content = upload.file.read()
    dest_path.write_bytes(content)

    record = File(
        agency_id=ctx.agency_id,
        task_id=task_id,
        uploaded_by=ctx.user_id,
        filename=original_name,
        storage_path=str(dest_path),
        mime_type=upload.content_type or "application/octet-stream",
        visibility=visibility,
        approval_status=FileApprovalStatus.PENDING,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


# List files visible to the caller on a visible task.
def list_task_files(
    db: Session,
    ctx: RequestContext,
    task_id: uuid.UUID,
) -> list[File]:
    get_task_or_404(db=db, ctx=ctx, task_id=task_id)
    stmt = visible_files_stmt(ctx, task_id=task_id).order_by(
        File.created_at.asc(), File.id.asc()
    )
    return list(db.scalars(stmt).all())


# Allow a client_user to approve or request changes on a visible file.
def update_file_approval(
    db: Session,
    ctx: RequestContext,
    file_id: uuid.UUID,
    payload: FileApprovalRequest,
) -> File:
    record = db.scalar(visible_files_stmt(ctx).where(File.id == file_id))
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found",
        )

    record.approval_status = payload.approval_status
    db.commit()
    db.refresh(record)
    return record


# Build per-project dashboard metrics strictly scoped by the shared visibility policy.
def get_dashboard_summary(
    db: Session,
    ctx: RequestContext,
) -> list[ProjectDashboardItem]:
    projects = list(
        db.scalars(
            visible_projects_stmt(ctx).order_by(
                Project.created_at.asc(), Project.id.asc()
            )
        ).all()
    )
    if not projects:
        return []

    visible_task_ids = visible_tasks_stmt(ctx).with_only_columns(Task.id)

    # Aggregate task counts per (project_id, status) over visible tasks only.
    status_rows = db.execute(
        select(Task.project_id, Task.status, func.count(Task.id))
        .where(Task.id.in_(visible_task_ids))
        .group_by(Task.project_id, Task.status)
    ).all()

    counts_by_project: dict[uuid.UUID, dict[str, int]] = {
        p.id: {s.value: 0 for s in TaskStatus} for p in projects
    }
    for project_id, task_status, count in status_rows:
        if project_id in counts_by_project:
            counts_by_project[project_id][task_status.value] = int(count)

    # Aggregate logged minutes per project over visible tasks only.
    time_rows = db.execute(
        select(Task.project_id, func.coalesce(func.sum(TimeEntry.duration_minutes), 0))
        .join(Task, Task.id == TimeEntry.task_id)
        .where(
            TimeEntry.agency_id == ctx.agency_id,
            Task.id.in_(visible_task_ids),
        )
        .group_by(Task.project_id)
    ).all()

    minutes_by_project: dict[uuid.UUID, int] = {p.id: 0 for p in projects}
    for project_id, total_minutes in time_rows:
        if project_id in minutes_by_project:
            minutes_by_project[project_id] = int(total_minutes)

    return [
        ProjectDashboardItem(
            project_id=p.id,
            project_name=p.name,
            client_id=p.client_id,
            task_counts=counts_by_project[p.id],
            total_minutes_logged=minutes_by_project[p.id],
            total_hours_logged=round(minutes_by_project[p.id] / 60, 2),
        )
        for p in projects
    ]
