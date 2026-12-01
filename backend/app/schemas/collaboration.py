from datetime import date, datetime
import uuid

from pydantic import BaseModel, Field, field_validator

from app.models.work import FileApprovalStatus, VisibilityLevel


class TimeEntryCreateRequest(BaseModel):
    duration_minutes: int = Field(gt=0)
    note: str | None = None
    logged_date: date


class TimeEntryResponse(BaseModel):
    id: uuid.UUID
    agency_id: uuid.UUID
    task_id: uuid.UUID
    user_id: uuid.UUID
    duration_minutes: int
    note: str | None
    logged_date: date
    created_at: datetime


class FileResponse(BaseModel):
    id: uuid.UUID
    agency_id: uuid.UUID
    task_id: uuid.UUID
    uploaded_by: uuid.UUID
    filename: str
    mime_type: str
    visibility: VisibilityLevel
    approval_status: FileApprovalStatus
    created_at: datetime


class FileApprovalRequest(BaseModel):
    approval_status: FileApprovalStatus

    @field_validator("approval_status")
    @classmethod
    def validate_decision(cls, value: FileApprovalStatus) -> FileApprovalStatus:
        if value not in (FileApprovalStatus.APPROVED, FileApprovalStatus.NEEDS_CHANGES):
            raise ValueError("approval_status must be 'approved' or 'needs_changes'")
        return value


class ProjectDashboardItem(BaseModel):
    project_id: uuid.UUID
    project_name: str
    client_id: uuid.UUID
    task_counts: dict[str, int]
    total_minutes_logged: int
    total_hours_logged: float
