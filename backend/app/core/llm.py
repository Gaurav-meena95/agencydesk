from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import hashlib
import json
import math
import re
import time
import uuid

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ai import AIUsageLog

# Rough per-1K token pricing for observability estimates (USD).
COST_PER_1K_TOKENS = {
    "stub-embed": 0.0,
    "stub-chat": 0.0,
    "text-embedding-3-small": 0.00002,
    "gpt-4o-mini": 0.00015,
    "gemini-2.0-flash": 0.0001,
    "llama-3.3-70b-versatile": 0.00059,
    "llama-3.1-8b-instant": 0.00005,
}


@dataclass
class EmbedResult:
    vectors: list[list[float]]
    prompt_tokens: int
    model: str


@dataclass
class LLMResult:
    content: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    tool_calls: list[dict] = field(default_factory=list)


class LLMProvider(ABC):
    # Generate dense vector embeddings for a batch of texts.
    @abstractmethod
    def embed(self, texts: list[str]) -> EmbedResult:
        raise NotImplementedError

    # Generate a chat completion (with optional tool definitions).
    @abstractmethod
    def complete(
        self,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> LLMResult:
        raise NotImplementedError


_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "about", "did", "do", "does", "for", "from",
        "how", "in", "is", "it", "me", "of", "on", "or", "say", "tell", "that",
        "the", "this", "to", "what", "when", "where", "which", "who", "with",
    }
)


# Build a deterministic L2-normalized unit vector from content tokens so offline
# cosine similarity in pgvector reflects real keyword overlap.
def _hash_embed_text(text: str, dim: int) -> list[float]:
    vec = [0.0] * dim
    raw_tokens = re.findall(r"[a-z0-9]+", text.lower())
    tokens = [t for t in raw_tokens if t not in _STOPWORDS] or raw_tokens
    if not tokens:
        vec[0] = 1.0
        return vec

    for tok in tokens:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if (digest[4] % 2 == 0) else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


# Build deterministic tool plans from user instructions for offline agent tests.
def _stub_agent_plan(prompt_text: str) -> dict:
    lower = prompt_text.lower()
    proj_match = re.search(r"PROJECT_ID=([0-9a-fA-F-]+)", prompt_text)
    task_match = re.search(r"TASK_ID=([0-9a-fA-F-]+)", prompt_text)
    project_id = proj_match.group(1) if proj_match else None
    task_id = task_match.group(1) if task_match else None

    steps: list[dict] = []

    if ("create" in lower or "brief" in lower or "tasks" in lower) and project_id:
        count = 3 if "3 tasks" in lower else (2 if "2 tasks" in lower else 1)
        for idx in range(1, count + 1):
            steps.append(
                {
                    "tool_name": "create_task",
                    "arguments": {
                        "project_id": project_id,
                        "title": f"Brief Deliverable {idx}",
                        "priority": "medium",
                        "visibility": "client_visible",
                    },
                }
            )

    if ("status" in lower or "mark" in lower or "done" in lower) and task_id:
        steps.append(
            {
                "tool_name": "update_task",
                "arguments": {"task_id": task_id, "status": "done"},
            }
        )

    if "log" in lower and task_id:
        mins_match = re.search(r"(\d+)\s*m", lower)
        mins = int(mins_match.group(1)) if mins_match else 30
        steps.append(
            {
                "tool_name": "log_time",
                "arguments": {
                    "task_id": task_id,
                    "duration_minutes": mins,
                    "note": "Agent-planned work",
                },
            }
        )

    if "comment" in lower and task_id:
        steps.append(
            {
                "tool_name": "add_comment",
                "arguments": {
                    "task_id": task_id,
                    "body": "Follow-up note from assistant.",
                    "visibility": "client_visible",
                },
            }
        )

    if not steps:
        if "search" in lower:
            steps.append({"tool_name": "search_tasks", "arguments": {"project_id": project_id}})
        else:
            steps.append({"tool_name": "get_project_summary", "arguments": {"project_id": project_id}})

    return {"steps": steps}


class StubLLMProvider(LLMProvider):
    # Deterministic offline provider for tests, evals, and zero-key local setup.
    def __init__(self, dim: int = settings.EMBEDDING_DIM) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> EmbedResult:
        vectors = [_hash_embed_text(t, self.dim) for t in texts]
        tokens = sum(max(1, len(t.split())) for t in texts)
        return EmbedResult(vectors=vectors, prompt_tokens=tokens, model="stub-embed")

    def complete(
        self,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> LLMResult:
        last_user = ""
        for msg in reversed(messages):
            if msg.get("role") == "user":
                last_user = str(msg.get("content", ""))
                break

        if system_prompt.startswith("AGENT_PLANNER"):
            content = json.dumps(_stub_agent_plan(last_user))
        else:
            # Parse retrieved sources from the <retrieved_data> block if present.
            sources = re.findall(
                r"\[SOURCE:\s*(task|comment|file):([0-9a-fA-F-]+)\]\s*(.+)",
                last_user,
            )
            if not sources:
                answer = {
                    "answer": "I don't have enough information in the projects you have access to.",
                    "citations": [],
                    "abstained": True,
                }
            else:
                top_snippets = [snippet.strip() for _, _, snippet in sources[:2]]
                citations = [
                    {"source_type": s_type, "source_id": s_id, "snippet": snip[:160]}
                    for s_type, s_id, snip in sources[:3]
                ]
                answer = {
                    "answer": "Based on your accessible project records: " + " | ".join(top_snippets),
                    "citations": citations,
                    "abstained": False,
                }
            content = json.dumps(answer)

        prompt_tokens = max(1, (len(system_prompt) + len(last_user)) // 4)
        completion_tokens = max(1, len(content) // 4)
        return LLMResult(
            content=content,
            model="stub-chat",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )


class OpenAILLMProvider(LLMProvider):
    # Minimal OpenAI HTTP provider using httpx (requires LLM_API_KEY).
    def __init__(self) -> None:
        if not settings.LLM_API_KEY:
            raise RuntimeError("LLM_API_KEY must be set when LLM_PROVIDER=openai")
        self.headers = {
            "Authorization": f"Bearer {settings.LLM_API_KEY}",
            "Content-Type": "application/json",
        }

    def embed(self, texts: list[str]) -> EmbedResult:
        if not texts:
            return EmbedResult(vectors=[], prompt_tokens=0, model=settings.EMBEDDING_MODEL)
        resp = httpx.post(
            "https://api.openai.com/v1/embeddings",
            headers=self.headers,
            json={"model": settings.EMBEDDING_MODEL, "input": texts},
            timeout=30.0,
        )
        resp.raise_for_status()
        data = resp.json()
        vectors = [item["embedding"] for item in data["data"]]
        tokens = data.get("usage", {}).get("prompt_tokens", 0)
        return EmbedResult(vectors=vectors, prompt_tokens=tokens, model=settings.EMBEDDING_MODEL)

    def complete(
        self,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> LLMResult:
        payload: dict = {
            "model": settings.LLM_MODEL,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "temperature": 0.1,
        }
        if tools:
            payload["tools"] = tools
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers=self.headers,
            json=payload,
            timeout=45.0,
        )
        resp.raise_for_status()
        data = resp.json()
        msg = data["choices"][0]["message"]
        usage = data.get("usage", {})
        return LLMResult(
            content=msg.get("content") or "",
            model=settings.LLM_MODEL,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            tool_calls=msg.get("tool_calls") or [],
        )


class GroqLLMProvider(LLMProvider):
    # Groq OpenAI-compatible chat provider; uses local 1536-dim embeddings so pgvector schema stays unified.
    def __init__(self) -> None:
        if not settings.LLM_API_KEY:
            raise RuntimeError("LLM_API_KEY must be set when LLM_PROVIDER=groq")
        self.headers = {
            "Authorization": f"Bearer {settings.LLM_API_KEY}",
            "Content-Type": "application/json",
        }
        self.model = settings.LLM_MODEL or "llama-3.3-70b-versatile"

    def embed(self, texts: list[str]) -> EmbedResult:
        vectors = [_hash_embed_text(t, settings.EMBEDDING_DIM) for t in texts]
        tokens = sum(max(1, len(t.split())) for t in texts)
        return EmbedResult(vectors=vectors, prompt_tokens=tokens, model="local-hash-1536")

    def complete(
        self,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> LLMResult:
        payload: dict = {
            "model": self.model,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
        }
        resp = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=self.headers,
            json=payload,
            timeout=45.0,
        )
        if resp.is_error:
            raise RuntimeError(
                f"Groq API error {resp.status_code} (model={self.model}): {resp.text}"
            )
        data = resp.json()
        msg = data["choices"][0]["message"]
        usage = data.get("usage", {})
        return LLMResult(
            content=msg.get("content") or "",
            model=self.model,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            tool_calls=msg.get("tool_calls") or [],
        )


# Select the configured LLM provider via environment variable.
def get_llm_provider() -> LLMProvider:
    provider_name = settings.LLM_PROVIDER.strip().lower()
    if provider_name == "stub":
        return StubLLMProvider()
    if provider_name == "openai":
        return OpenAILLMProvider()
    if provider_name == "groq":
        return GroqLLMProvider()
    raise ValueError(f"Unsupported LLM_PROVIDER: {settings.LLM_PROVIDER}")


def _record_usage(
    db: Session,
    agency_id: uuid.UUID,
    user_id: uuid.UUID | None,
    operation: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
) -> None:
    rate = COST_PER_1K_TOKENS.get(model, 0.0001)
    cost = ((prompt_tokens + completion_tokens) / 1000.0) * rate
    db.add(
        AIUsageLog(
            agency_id=agency_id,
            user_id=user_id,
            operation=operation,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            estimated_cost_usd=round(cost, 6),
        )
    )
    db.flush()


# Run embedding call and persist token/latency/cost telemetry.
def embed_with_logging(
    db: Session,
    agency_id: uuid.UUID,
    user_id: uuid.UUID | None,
    texts: list[str],
) -> EmbedResult:
    provider = get_llm_provider()
    start = time.perf_counter()
    result = provider.embed(texts)
    latency_ms = int((time.perf_counter() - start) * 1000)
    _record_usage(
        db=db,
        agency_id=agency_id,
        user_id=user_id,
        operation="embed",
        model=result.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=0,
        latency_ms=latency_ms,
    )
    return result


# Run chat completion call and persist token/latency/cost telemetry.
def complete_with_logging(
    db: Session,
    agency_id: uuid.UUID,
    user_id: uuid.UUID | None,
    operation: str,
    system_prompt: str,
    messages: list[dict],
    tools: list[dict] | None = None,
) -> LLMResult:
    provider = get_llm_provider()
    start = time.perf_counter()
    result = provider.complete(system_prompt=system_prompt, messages=messages, tools=tools)
    latency_ms = int((time.perf_counter() - start) * 1000)
    _record_usage(
        db=db,
        agency_id=agency_id,
        user_id=user_id,
        operation=operation,
        model=result.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        latency_ms=latency_ms,
    )
    return result
