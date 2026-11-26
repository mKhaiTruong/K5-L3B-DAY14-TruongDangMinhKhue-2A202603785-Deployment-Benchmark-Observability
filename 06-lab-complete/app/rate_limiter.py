"""
Rate limiting (tiêu chí 7) — sliding window trên Redis sorted set.

  • Mỗi API key tối đa RATE_LIMIT_PER_MINUTE request trong 60 giây
  • Vượt giới hạn → HTTP 429 kèm header Retry-After
  • State nằm trong Redis: mọi worker / instance dùng chung, còn nguyên sau khi restart
"""
import hashlib
import time
import uuid

from fastapi import HTTPException

from app.config import settings
from app.redis_client import r

WINDOW_SECONDS = 60


def _bucket_key(api_key: str) -> str:
    """Tạo tên key Redis cho một API key (băm SHA-256 để không lưu key thật trong Redis)."""
    digest = hashlib.sha256(api_key.encode()).hexdigest()[:16]
    return f"ratelimit:{digest}"


def check_rate_limit(key: str) -> None:
    """Chặn request nếu API key đã vượt giới hạn trong 60 giây gần nhất.

    Mỗi request là một member của sorted set, score là thời điểm gọi.
    Các lệnh chạy trong một transaction (MULTI/EXEC) nên nhiều worker
    gọi cùng lúc vẫn đếm đúng.

    Args:
        key: API key của request (đã qua ``verify_api_key``).

    Raises:
        HTTPException: 429 kèm header ``Retry-After`` khi vượt
            ``RATE_LIMIT_PER_MINUTE`` request / 60 giây.
    """
    limit = settings.rate_limit_per_minute
    bucket = _bucket_key(key)
    now = time.time()
    member = f"{now}-{uuid.uuid4().hex}"  # duy nhất, kể cả 2 request cùng thời điểm

    pipe = r.pipeline()  # mặc định transaction=True → MULTI ... EXEC
    pipe.zremrangebyscore(bucket, 0, now - WINDOW_SECONDS)  # bỏ request cũ hơn 60s
    pipe.zadd(bucket, {member: now})                          # ghi request này
    pipe.zcard(bucket)                                        # đếm số request trong cửa sổ
    pipe.expire(bucket, WINDOW_SECONDS)                       # key tự xóa khi không dùng nữa
    _, _, count, _ = pipe.execute()

    if count > limit:
        r.zrem(bucket, member)  # request bị chặn không tính vào lượt
        oldest = r.zrange(bucket, 0, 0, withscores=True)
        retry_after = int(oldest[0][1] + WINDOW_SECONDS - now) + 1 if oldest else WINDOW_SECONDS
        raise HTTPException(
            status_code=429,
            detail={
                "error": "Rate limit exceeded",
                "limit": limit,
                "window_seconds": WINDOW_SECONDS,
                "retry_after_seconds": retry_after,
            },
            headers={"Retry-After": str(retry_after)},
        )
