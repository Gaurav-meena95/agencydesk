from datetime import datetime
import uuid

from pydantic import BaseModel, Field


class ClientCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class ClientResponse(BaseModel):
    id: uuid.UUID
    agency_id: uuid.UUID
    name: str
    created_at: datetime


class ProjectCreateRequest(BaseModel):
    client_id: uuid.UUID
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None


class ProjectResponse(BaseModel):
    id: uuid.UUID
    agency_id: uuid.UUID
    client_id: uuid.UUID
    name: str
    description: str | None
    created_at: datetime


class ProjectMemberAssignRequest(BaseModel):
    user_id: uuid.UUID
