"""
Cost guard (tiêu chí 8) — Theo dõi chi phí LLM trong Redis.
"""
from datetime import datetime, timezone
from fastapi import HTTPException
from app.config import settings
from app.redis_client import r

# Giá USD / 1K tokens (tham khảo gpt-4o-mini)
PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006

_memory_daily: dict[str, float] = {}
_memory_monthly: dict[str, float] = {}


def _keys() -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    return f"cost:daily:{now.strftime('%Y-%m-%d')}", f"cost:monthly:{now.strftime('%Y-%m')}"


def check_budget() -> None:
    """Gọi TRƯỚC khi gọi LLM. Hết budget → raise HTTPException(status_code=402)."""
    daily_key, monthly_key = _keys()
    daily_spent = _memory_daily.get(daily_key, 0.0)
    monthly_spent = _memory_monthly.get(monthly_key, 0.0)

    if r is not None:
        try:
            daily_val = r.get(daily_key)
            monthly_val = r.get(monthly_key)
            daily_spent = float(daily_val) if daily_val is not None else 0.0
            monthly_spent = float(monthly_val) if monthly_val is not None else 0.0
        except Exception:
            pass

    if daily_spent >= settings.daily_budget_usd or monthly_spent >= settings.monthly_budget_usd:
        raise HTTPException(
            status_code=402,
            detail="Budget exceeded",
        )


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Gọi SAU khi gọi LLM. Cộng chi phí của request vào tổng, trả về chi phí request."""
    cost = (input_tokens / 1000.0) * PRICE_INPUT_PER_1K + (
        output_tokens / 1000.0
    ) * PRICE_OUTPUT_PER_1K
    daily_key, monthly_key = _keys()

    if r is not None:
        try:
            r.incrbyfloat(daily_key, cost)
            r.expire(daily_key, 2 * 24 * 3600)
            r.incrbyfloat(monthly_key, cost)
            r.expire(monthly_key, 32 * 24 * 3600)
            return cost
        except Exception:
            pass

    _memory_daily[daily_key] = _memory_daily.get(daily_key, 0.0) + cost
    _memory_monthly[monthly_key] = _memory_monthly.get(monthly_key, 0.0) + cost
    return cost
