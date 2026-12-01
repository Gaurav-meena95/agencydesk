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


# Build a deterministic L2-normalized unit vector from word tokens so offline
# cosine similarity in pgvector reflects real keyword overlap.
def _hash_embed_text(text: str, dim: int) -> list[float]:
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9]+", text.lower())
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


# Select the configured LLM provider via environment variable.
def get_llm_provider() -> LLMProvider:
    provider_name = settings.LLM_PROVIDER.strip().lower()
    if provider_name == "stub":
        return StubLLMProvider()
    if provider_name == "openai":
        return OpenAILLMProvider()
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
