from datetime import datetime
import uuid

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.identity import InviteStatus, MembershipRole


class InviteCreateRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: MembershipRole
    client_id: uuid.UUID | None = None

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned:
            raise ValueError("Invalid email format")
        return cleaned

    # Match the database check constraint at the API boundary.
    @model_validator(mode="after")
    def validate_role_client_coupling(self) -> "InviteCreateRequest":
        if self.role == MembershipRole.CLIENT_USER and self.client_id is None:
            raise ValueError("client_id is required when role is client_user")
        if self.role != MembershipRole.CLIENT_USER and self.client_id is not None:
            raise ValueError("client_id must be null for staff roles")
        return self


class InviteResponse(BaseModel):
    id: uuid.UUID
    agency_id: uuid.UUID
    email: str
    role: MembershipRole
    client_id: uuid.UUID | None
    token: str
    status: InviteStatus
    expires_at: datetime


class InviteAcceptRequest(BaseModel):
    token: str = Field(min_length=10, max_length=255)
    password: str | None = Field(default=None, min_length=6, max_length=128)
    full_name: str | None = Field(default=None, min_length=1, max_length=255)


class InviteAcceptResponse(BaseModel):
    user_id: uuid.UUID
    agency_id: uuid.UUID
    role: MembershipRole
    client_id: uuid.UUID | None