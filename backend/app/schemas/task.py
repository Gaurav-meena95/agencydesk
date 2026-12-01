from datetime import date, datetime
import uuid

from pydantic import BaseModel, Field

from app.models.work import TaskPriority, TaskStatus, VisibilityLevel


class TaskCreateRequest(BaseModel):
    project_id: uuid.UUID
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    status: TaskStatus = TaskStatus.TODO
    priority: TaskPriority = TaskPriority.MEDIUM
    visibility: VisibilityLevel = VisibilityLevel.INTERNAL
    assignee_id: uuid.UUID | None = None
    due_date: date | None = None


class TaskUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    visibility: VisibilityLevel | None = None
    assignee_id: uuid.UUID | None = None
    due_date: date | None = None


class TaskResponse(BaseModel):
    id: uuid.UUID
    agency_id: uuid.UUID
    project_id: uuid.UUID
    title: str
    description: str | None
    status: TaskStatus
    priority: TaskPriority
    visibility: VisibilityLevel
    assignee_id: uuid.UUID | None
    due_date: date | None
    created_at: datetime
    updated_at: datetime


class CommentCreateRequest(BaseModel):
    body: str = Field(min_length=1)
    visibility: VisibilityLevel = VisibilityLevel.INTERNAL


class CommentResponse(BaseModel):
    id: uuid.UUID
    agency_id: uuid.UUID
    task_id: uuid.UUID
    author_id: uuid.UUID
    body: str
    visibility: VisibilityLevel
    created_at: datetime
