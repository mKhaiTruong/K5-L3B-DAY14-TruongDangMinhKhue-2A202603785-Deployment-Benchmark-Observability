"""
Kết nối Redis dùng chung cho rate limiter và cost guard.

  • Đọc REDIS_URL từ config
  • Tạo client nhưng KHÔNG kết nối lúc import: app vẫn khởi động được khi Redis chưa sẵn sàng
  • Timeout ngắn để /ready trả 503 nhanh khi Redis chết, thay vì treo
"""
import redis

from app.config import settings

r = redis.Redis.from_url(
    settings.redis_url,
    decode_responses=True,     # trả về str thay vì bytes
    socket_connect_timeout=1,  # tối đa 1s để mở kết nối
    socket_timeout=1,          # tối đa 1s chờ mỗi lệnh
)


def redis_healthy() -> bool:
    """Kiểm tra Redis còn kết nối được không, dùng cho GET /ready.

    Returns:
        True nếu lệnh PING thành công; False nếu lỗi kết nối hoặc timeout.
    """
    try:
        return bool(r.ping())
    except redis.RedisError:
        return False
