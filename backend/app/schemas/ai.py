from datetime import datetime
import uuid

from pydantic import BaseModel, Field

from app.models.ai import ChunkSourceType


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    session_id: uuid.UUID | None = None
    top_k: int = Field(default=5, ge=1, le=15)


class CitationItem(BaseModel):
    source_type: ChunkSourceType
    source_id: uuid.UUID
    snippet: str


class AskResponse(BaseModel):
    session_id: uuid.UUID
    answer: str
    citations: list[CitationItem]
    abstained: bool


class ChatMessageResponse(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    citations: list[CitationItem] | None = None
    created_at: datetime
