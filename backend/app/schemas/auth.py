import uuid

from pydantic import BaseModel, Field, field_validator

from app.models.identity import MembershipRole


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)
    agency_slug: str | None = Field(default=None, min_length=1, max_length=120)

    # Normalize email so lookups are consistently lowercase and whitespace-free.
    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned:
            raise ValueError("Invalid email format")
        return cleaned


class AgencyOption(BaseModel):
    agency_id: uuid.UUID
    agency_name: str
    agency_slug: str
    role: MembershipRole
    client_id: uuid.UUID | None = None


class LoginResponse(BaseModel):
    requires_agency_selection: bool = False
    agencies: list[AgencyOption] = Field(default_factory=list)
    access_token: str | None = None
    token_type: str = "bearer"
    agency_id: uuid.UUID | None = None
    role: MembershipRole | None = None
    client_id: uuid.UUID | None = None


class RequestContext(BaseModel):
    user_id: uuid.UUID
    agency_id: uuid.UUID
    role: MembershipRole
    client_id: uuid.UUID | None = None