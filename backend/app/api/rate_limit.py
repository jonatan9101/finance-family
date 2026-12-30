from collections import OrderedDict
import logging
import os
import threading
import time
from typing import Callable, List, Optional
from fastapi import Depends, HTTPException, Request, status
from backend.app.api.dependencies import get_app_env, get_current_user_id


security_logger = logging.getLogger("backend.app.security")


class SlidingWindowRateLimiter:
    """Bounded in-memory sliding-window rate limiter (per bucket + actor key).

    Protects expensive endpoints (LLM/RAG, OCR/PDF uploads, pairing code generation)
    against abuse and wallet-drain DoS (OWASP API4:2023 / LLM10:2025).
    """

    def __init__(self, max_tracked_keys: int = 5000) -> None:
        self.max_tracked_keys = max(100, int(max_tracked_keys))
        self._lock = threading.Lock()
        self._hits: OrderedDict[str, List[float]] = OrderedDict()

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def check_and_record(
        self,
        *,
        bucket: str,
        actor_key: str,
        max_requests: int,
        window_seconds: int,
        now: Optional[float] = None,
    ) -> tuple[bool, int]:
        """Returns (allowed, retry_after_seconds)."""
        current = time.monotonic() if now is None else now
        cutoff = current - float(window_seconds)
        composite_key = f"{bucket}:{actor_key}"

        with self._lock:
            timestamps = [ts for ts in self._hits.get(composite_key, []) if ts > cutoff]
            if len(timestamps) >= max_requests:
                oldest = timestamps[0]
                retry_after = max(1, int(window_seconds - (current - oldest)) + 1)
                self._hits[composite_key] = timestamps
                self._hits.move_to_end(composite_key)
                return False, retry_after

            timestamps.append(current)
            self._hits[composite_key] = timestamps
            self._hits.move_to_end(composite_key)
            while len(self._hits) > self.max_tracked_keys:
                self._hits.popitem(last=False)
            return True, 0


_default_rate_limiter = SlidingWindowRateLimiter()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    return _default_rate_limiter


def reset_rate_limiter() -> None:
    _default_rate_limiter.reset()


def is_rate_limiting_enabled() -> bool:
    raw = os.getenv("RATE_LIMIT_ENABLED", "").strip().lower()
    if raw in ("true", "1", "yes"):
        return True
    if raw in ("false", "0", "no"):
        return False
    # Enabled by default in development and production; opt-in during automated tests
    return get_app_env() != "test"


def rate_limit(
    *,
    bucket: str,
    max_requests: int,
    window_seconds: int,
) -> Callable:
    """FastAPI dependency enforcing per-user/IP sliding-window rate limits."""

    async def _dependency(
        request: Request,
        user_id: str = Depends(get_current_user_id),
    ) -> None:
        if not is_rate_limiting_enabled():
            return

        client_host = request.client.host if request.client else "unknown"
        actor_key = f"u:{user_id}" if user_id else f"ip:{client_host}"
        allowed, retry_after = _default_rate_limiter.check_and_record(
            bucket=bucket,
            actor_key=actor_key,
            max_requests=max_requests,
            window_seconds=window_seconds,
        )
        if not allowed:
            security_logger.warning(
                "Rate limit exceeded bucket=%s path=%s retry_after=%s",
                bucket,
                request.url.path,
                retry_after,
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Has realizado demasiadas solicitudes en poco tiempo. Espera unos segundos e intenta nuevamente.",
                headers={"Retry-After": str(retry_after)},
            )

    return _dependency
