"""Test việc đọc cấu hình từ biến môi trường."""
import pytest

from app.config import Settings


def test_reads_values_from_env(monkeypatch):
    """Đọc đúng giá trị và kiểu dữ liệu từ env."""
    monkeypatch.setenv("PORT", "9000")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "5")
    monkeypatch.setenv("DAILY_BUDGET_USD", "0.5")
    s = Settings()
    assert s.port == 9000
    assert s.rate_limit_per_minute == 5
    assert s.daily_budget_usd == 0.5


def test_empty_env_falls_back_to_default(monkeypatch):
    """Biến để trống thì dùng mặc định, không crash vì int("")."""
    monkeypatch.setenv("PORT", "")
    assert Settings().port == 8000


def test_production_requires_api_key(monkeypatch):
    """Production thiếu AGENT_API_KEY thì báo lỗi ngay lúc khởi động."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("AGENT_API_KEY", raising=False)
    with pytest.raises(ValueError):
        Settings()
