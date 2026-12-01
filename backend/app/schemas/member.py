import uuid

from pydantic import BaseModel


class MemberRemovalResponse(BaseModel):
    user_id: uuid.UUID
    agency_id: uuid.UUID
    unassigned_tasks_count: int
