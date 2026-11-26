"""Test cost guard trên Redis thật (container tạm, đặt bằng TEST_REDIS_URL)."""
import os

import pytest
import redis
from fastapi import HTTPException

from app import cost_guard

TEST_REDIS_URL = os.getenv("TEST_REDIS_URL", "redis://127.0.0.1:6390/0")
_client = redis.Redis.from_url(TEST_REDIS_URL, decode_responses=True, socket_connect_timeout=1)

try:
    _client.ping()
    _REDIS_UP = True
except redis.RedisError:
    _REDIS_UP = False

pytestmark = pytest.mark.skipif(not _REDIS_UP, reason=f"cần Redis ở {TEST_REDIS_URL}")


@pytest.fixture(autouse=True)
def _use_test_redis(monkeypatch):
    """Trỏ cost guard vào Redis test và xóa tổng chi phí hôm nay trước mỗi test."""
    monkeypatch.setattr(cost_guard, "r", _client)
    _client.delete(cost_guard._daily_key())
    yield
    _client.delete(cost_guard._daily_key())


def test_record_cost_returns_request_cost():
    cost = cost_guard.record_cost(1000, 1000)
    assert cost == pytest.approx(cost_guard.PRICE_INPUT_PER_1K + cost_guard.PRICE_OUTPUT_PER_1K)


def test_costs_accumulate_in_redis():
    cost_guard.record_cost(1000, 0)
    cost_guard.record_cost(1000, 0)
    total = float(_client.get(cost_guard._daily_key()))
    assert total == pytest.approx(2 * cost_guard.PRICE_INPUT_PER_1K)


def test_under_budget_passes(monkeypatch):
    monkeypatch.setattr(cost_guard.settings, "daily_budget_usd", 1.0)
    cost_guard.record_cost(10, 10)
    cost_guard.check_budget()  # không raise


def test_over_budget_returns_402(monkeypatch):
    """Giống script chấm: budget rất nhỏ → 402 sau khi đã tiêu."""
    monkeypatch.setattr(cost_guard.settings, "daily_budget_usd", 0.000001)
    cost_guard.check_budget()  # chưa tiêu gì → còn qua được
    cost_guard.record_cost(10, 50)
    with pytest.raises(HTTPException) as exc:
        cost_guard.check_budget()
    assert exc.value.status_code == 402


def test_daily_key_uses_utc_date_and_has_ttl():
    cost_guard.record_cost(1, 1)
    key = cost_guard._daily_key()
    assert key.startswith("cost:daily:")
    assert 0 < _client.ttl(key) <= cost_guard._KEY_TTL_SECONDS
