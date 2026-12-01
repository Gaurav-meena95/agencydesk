from collections.abc import Generator

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, engine
from app.core.rate_limit import reset_rate_limiter
from app.main import app


# Truncate all application tables before each test for clean, isolated real-DB runs.
@pytest.fixture(autouse=True)
def clean_db() -> Generator[None, None, None]:
    reset_rate_limiter()
    tables = [
        "agent_runs",
        "ai_usage_logs",
        "ai_chat_messages",
        "ai_chat_sessions",
        "document_chunks",
        "files",
        "time_entries",
        "comments",
        "tasks",
        "project_members",
        "projects",
        "invites",
        "memberships",
        "clients",
        "users",
        "agencies",
    ]
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture()
def db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as c:
        yield c
