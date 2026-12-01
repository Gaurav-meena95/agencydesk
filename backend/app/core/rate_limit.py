from collections import defaultdict, deque
from threading import Lock
import time
import uuid

from fastapi import Depends, HTTPException, status

from app.api.deps import get_current_context
from app.core.config import settings
from app.schemas.auth import RequestContext

_WINDOW_SECONDS = 60.0
_agency_hits: dict[uuid.UUID, deque[float]] = defaultdict(deque)
_lock = Lock()


# Reset in-memory rate limiter buckets (useful between isolated test cases).
def reset_rate_limiter() -> None:
    with _lock:
        _agency_hits.clear()


# Enforce a per-agency sliding-window rate limit on all /api/v1/ai/* endpoints.
def enforce_ai_rate_limit(
    ctx: RequestContext = Depends(get_current_context),
) -> RequestContext:
    now = time.monotonic()
    limit = settings.AI_RATE_LIMIT_PER_MIN

    with _lock:
        bucket = _agency_hits[ctx.agency_id]
        cutoff = now - _WINDOW_SECONDS
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Agency AI rate limit exceeded; please retry shortly",
            )
        bucket.append(now)

    return ctx
