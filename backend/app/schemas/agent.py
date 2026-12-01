from datetime import datetime
import uuid

from pydantic import BaseModel, Field

from app.models.ai import AgentRunStatus


class AgentPlanRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    project_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class PlannedToolStep(BaseModel):
    tool_name: str
    arguments: dict = Field(default_factory=dict)


class AgentRunResponse(BaseModel):
    id: uuid.UUID
    agency_id: uuid.UUID
    user_id: uuid.UUID
    prompt: str
    status: AgentRunStatus
    plan_json: list[dict]
    trace_json: dict
    idempotency_key: str
    created_at: datetime
    updated_at: datetime
