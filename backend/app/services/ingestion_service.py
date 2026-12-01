from pathlib import Path
import uuid

from docx import Document as DocxDocument
from pypdf import PdfReader
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.llm import embed_with_logging
from app.models.ai import ChunkSourceType, DocumentChunk
from app.models.work import Comment, File, Task


# Extract plain text from PDF, DOCX, Markdown, or plain-text files.
def extract_file_text(storage_path: str, mime_type: str, filename: str) -> str:
    path = Path(storage_path)
    if not path.exists():
        return ""

    lower_name = filename.lower()
    if lower_name.endswith(".pdf") or mime_type == "application/pdf":
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()

    if lower_name.endswith(".docx") or "wordprocessingml" in mime_type:
        doc = DocxDocument(str(path))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip()).strip()

    if lower_name.endswith((".md", ".txt", ".csv", ".json")) or mime_type.startswith("text/"):
        return path.read_text(encoding="utf-8", errors="ignore").strip()

    return ""


# Split text into overlapping character chunks for vector indexing.
def chunk_text(text: str, chunk_size: int = 500, overlap: int = 80) -> list[str]:
    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    step = max(1, chunk_size - overlap)
    while start < len(cleaned):
        end = start + chunk_size
        chunks.append(cleaned[start:end])
        if end >= len(cleaned):
            break
        start += step
    return chunks


# Replace all indexed chunks for a given source inside the agency boundary.
def reindex_source(
    db: Session,
    agency_id: uuid.UUID,
    project_id: uuid.UUID,
    source_type: ChunkSourceType,
    source_id: uuid.UUID,
    text_body: str,
    user_id: uuid.UUID | None = None,
) -> int:
    db.execute(
        delete(DocumentChunk).where(
            DocumentChunk.agency_id == agency_id,
            DocumentChunk.source_type == source_type,
            DocumentChunk.source_id == source_id,
        )
    )

    chunks = chunk_text(text_body)
    if not chunks:
        db.commit()
        return 0

    embed_res = embed_with_logging(
        db=db,
        agency_id=agency_id,
        user_id=user_id,
        texts=chunks,
    )
    for idx, (chunk_str, vec) in enumerate(zip(chunks, embed_res.vectors)):
        db.add(
            DocumentChunk(
                agency_id=agency_id,
                project_id=project_id,
                source_type=source_type,
                source_id=source_id,
                chunk_index=idx,
                content=chunk_str,
                embedding=vec,
            )
        )
    db.commit()
    return len(chunks)


# Background worker: index a task with its own isolated DB session.
def ingest_task_bg(task_id: uuid.UUID, user_id: uuid.UUID | None = None) -> None:
    db = SessionLocal()
    try:
        task = db.get(Task, task_id)
        if task is None:
            return
        body = f"{task.title}\n{task.description or ''}".strip()
        reindex_source(
            db=db,
            agency_id=task.agency_id,
            project_id=task.project_id,
            source_type=ChunkSourceType.TASK,
            source_id=task.id,
            text_body=body,
            user_id=user_id,
        )
    finally:
        db.close()


# Background worker: index a comment with its own isolated DB session.
def ingest_comment_bg(comment_id: uuid.UUID, user_id: uuid.UUID | None = None) -> None:
    db = SessionLocal()
    try:
        comment = db.get(Comment, comment_id)
        if comment is None:
            return
        task = db.get(Task, comment.task_id)
        if task is None:
            return
        reindex_source(
            db=db,
            agency_id=comment.agency_id,
            project_id=task.project_id,
            source_type=ChunkSourceType.COMMENT,
            source_id=comment.id,
            text_body=comment.body,
            user_id=user_id,
        )
    finally:
        db.close()


# Background worker: extract and index an uploaded file with its own DB session.
def ingest_file_bg(file_id: uuid.UUID, user_id: uuid.UUID | None = None) -> None:
    db = SessionLocal()
    try:
        record = db.get(File, file_id)
        if record is None:
            return
        task = db.get(Task, record.task_id)
        if task is None:
            return
        extracted = extract_file_text(
            storage_path=record.storage_path,
            mime_type=record.mime_type,
            filename=record.filename,
        )
        body = f"{record.filename}\n{extracted}".strip()
        reindex_source(
            db=db,
            agency_id=record.agency_id,
            project_id=task.project_id,
            source_type=ChunkSourceType.FILE,
            source_id=record.id,
            text_body=body,
            user_id=user_id,
        )
    finally:
        db.close()


# Synchronously index all existing tasks, comments, and files (used by seed/evals).
def index_all_existing(db: Session) -> int:
    total = 0
    for task in db.scalars(select(Task)).all():
        body = f"{task.title}\n{task.description or ''}".strip()
        total += reindex_source(
            db=db,
            agency_id=task.agency_id,
            project_id=task.project_id,
            source_type=ChunkSourceType.TASK,
            source_id=task.id,
            text_body=body,
        )
    for comment in db.scalars(select(Comment)).all():
        task = db.get(Task, comment.task_id)
        if task is not None:
            total += reindex_source(
                db=db,
                agency_id=comment.agency_id,
                project_id=task.project_id,
                source_type=ChunkSourceType.COMMENT,
                source_id=comment.id,
                text_body=comment.body,
            )
    for record in db.scalars(select(File)).all():
        task = db.get(Task, record.task_id)
        if task is not None:
            extracted = extract_file_text(
                storage_path=record.storage_path,
                mime_type=record.mime_type,
                filename=record.filename,
            )
            body = f"{record.filename}\n{extracted}".strip()
            total += reindex_source(
                db=db,
                agency_id=record.agency_id,
                project_id=task.project_id,
                source_type=ChunkSourceType.FILE,
                source_id=record.id,
                text_body=body,
            )
    return total
