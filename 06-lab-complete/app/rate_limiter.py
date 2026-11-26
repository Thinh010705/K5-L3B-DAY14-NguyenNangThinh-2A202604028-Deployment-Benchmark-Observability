"""
Rate limiting (tiêu chí 7) — Sliding window lưu trong Redis.
"""
import time
import uuid
from collections import defaultdict, deque
from fastapi import HTTPException
from app.config import settings
from app.redis_client import r

WINDOW_SECONDS = 60
_memory_windows: dict[str, deque[float]] = defaultdict(deque)


def check_rate_limit(key: str) -> None:
    """Kiểm tra giới hạn request/phút cho mỗi API key."""
    limit = settings.rate_limit_per_minute
    now = time.time()
    window_start = now - WINDOW_SECONDS

    if r is not None:
        try:
            redis_key = f"rate_limit:{key}"
            r.zremrangebyscore(redis_key, 0, window_start)
            current = r.zcard(redis_key)
            if current >= limit:
                oldest = r.zrange(redis_key, 0, 0, withscores=True)
                retry_after = max(1, int((oldest[0][1] + WINDOW_SECONDS) - now) + 1) if oldest else WINDOW_SECONDS
                raise HTTPException(
                    status_code=429,
                    detail="Rate limit exceeded",
                    headers={"Retry-After": str(retry_after)},
                )
            r.zadd(redis_key, {f"{now}:{uuid.uuid4().hex[:6]}": now})
            r.expire(redis_key, WINDOW_SECONDS + 5)
            return
        except HTTPException:
            raise
        except Exception:
            pass

    window = _memory_windows[key]
    while window and window[0] < window_start:
        window.popleft()
    if len(window) >= limit:
        retry_after = max(1, int((window[0] + WINDOW_SECONDS) - now) + 1)
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
    window.append(now)
