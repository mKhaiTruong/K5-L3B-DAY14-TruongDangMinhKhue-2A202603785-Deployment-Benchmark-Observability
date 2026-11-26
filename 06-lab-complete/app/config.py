"""
Config — 12-Factor: mọi cấu hình đọc từ biến môi trường.

Các biến (liệt kê đủ trong .env.example):
    PORT, ENVIRONMENT, AGENT_API_KEY, REDIS_URL,
    RATE_LIMIT_PER_MINUTE, DAILY_BUDGET_USD, APP_VERSION
"""
import os
from dataclasses import dataclass, field


def _env_int(name: str, default: int) -> int:
    """Đọc biến môi trường dạng số nguyên, trống hoặc thiếu thì dùng giá trị mặc định."""
    value = os.getenv(name)
    return int(value) if value else default


def _env_float(name: str, default: float) -> float:
    """Đọc biến môi trường dạng số thực, trống hoặc thiếu thì dùng giá trị mặc định."""
    value = os.getenv(name)
    return float(value) if value else default


@dataclass
class Settings:
    """Lưu cấu hình của agent, đọc từ biến môi trường mỗi khi tạo ``Settings()``.

    Mỗi field dùng ``default_factory`` nên giá trị được đọc lúc tạo object,
    không phải lúc Python định nghĩa class. Nhờ vậy test có thể đổi env rồi
    tạo ``Settings()`` mới để kiểm tra.
    """

    port: int = field(default_factory=lambda: _env_int("PORT", 8000))
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "development"))
    agent_api_key: str = field(default_factory=lambda: os.getenv("AGENT_API_KEY", ""))
    redis_url: str = field(
        default_factory=lambda: os.getenv("REDIS_URL", "redis://localhost:6379/0")
    )
    rate_limit_per_minute: int = field(
        default_factory=lambda: _env_int("RATE_LIMIT_PER_MINUTE", 10)
    )
    daily_budget_usd: float = field(default_factory=lambda: _env_float("DAILY_BUDGET_USD", 1.0))
    app_version: str = field(default_factory=lambda: os.getenv("APP_VERSION", "1.0.0"))

    def __post_init__(self) -> None:
        """Kiểm tra cấu hình bắt buộc ngay lúc khởi động (fail fast).

        Raises:
            ValueError: Thiếu ``AGENT_API_KEY`` khi ``ENVIRONMENT=production``.
        """
        if self.environment == "production" and not self.agent_api_key:
            raise ValueError("AGENT_API_KEY must be set when ENVIRONMENT=production")


settings = Settings()
