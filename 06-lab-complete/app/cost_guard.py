"""
Cost guard (tiêu chí 8).

  • Cộng dồn chi phí LLM (tính theo token) vào Redis, theo từng ngày (UTC)
  • Tổng chi phí trong ngày ≥ DAILY_BUDGET_USD → HTTP 402
"""

from datetime import datetime, timezone

from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

# Giá USD / 1K tokens (tham khảo gpt-4o-mini)
PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006

_KEY_TTL_SECONDS = 2 * 24 * 3600  # giữ 2 ngày rồi Redis tự xóa


def _daily_key() -> str:
    """Tạo tên key Redis cho tổng chi phí của ngày hôm nay (UTC), vd ``cost:daily:2026-11-26``."""
    return f"cost:daily:{datetime.now(timezone.utc):%Y-%m-%d}"


def check_budget() -> None:
    """Chặn request khi tổng chi phí hôm nay đã chạm ngân sách. Gọi TRƯỚC khi gọi LLM.

    Raises:
        HTTPException: 402 khi tổng chi phí hôm nay ≥ ``DAILY_BUDGET_USD``.
    """
    spent = float(r.get(_daily_key()) or 0)
    if spent >= settings.daily_budget_usd:
        raise HTTPException(
            status_code=402,
            detail={
                "error": "Daily budget exceeded",
                "spent_usd": round(spent, 6),
                "budget_usd": settings.daily_budget_usd,
                "resets_at": "00:00 UTC",
            },
        )


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Cộng chi phí của một request vào tổng hôm nay. Gọi SAU khi gọi LLM.

    Args:
        input_tokens: Số token của câu hỏi.
        output_tokens: Số token của câu trả lời.

    Returns:
        Chi phí (USD) của riêng request này, vd ``0.0000186``.
    """
    cost = (input_tokens / 1000) * PRICE_INPUT_PER_1K + (output_tokens / 1000) * PRICE_OUTPUT_PER_1K
    key = _daily_key()
    pipe = r.pipeline()
    pipe.incrbyfloat(key, cost)            # cộng atomic, nhiều worker không đè nhau
    pipe.expire(key, _KEY_TTL_SECONDS)
    pipe.execute()
    return cost