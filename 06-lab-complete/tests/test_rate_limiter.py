"""Test rate limiter trên Redis thật (container tạm, đặt bằng TEST_REDIS_URL)."""
import os
import uuid

import pytest
import redis
from fastapi import HTTPException

from app import rate_limiter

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
    """Trỏ rate limiter vào Redis test, giới hạn 3 request/phút."""
    monkeypatch.setattr(rate_limiter, "r", _client)
    monkeypatch.setattr(rate_limiter.settings, "rate_limit_per_minute", 3)


def _new_key() -> str:
    return "test-" + uuid.uuid4().hex


def test_allows_up_to_limit_then_429_with_retry_after():
    key = _new_key()
    for _ in range(3):
        rate_limiter.check_rate_limit(key)
    with pytest.raises(HTTPException) as exc:
        rate_limiter.check_rate_limit(key)
    assert exc.value.status_code == 429
    assert int(exc.value.headers["Retry-After"]) >= 1


def test_blocked_request_is_not_counted():
    """Request bị 429 không được ghi vào sorted set."""
    key = _new_key()
    for _ in range(3):
        rate_limiter.check_rate_limit(key)
    for _ in range(5):
        with pytest.raises(HTTPException):
            rate_limiter.check_rate_limit(key)
    assert _client.zcard(rate_limiter._bucket_key(key)) == 3


def test_keys_are_independent():
    """Mỗi API key có bộ đếm riêng."""
    a, b = _new_key(), _new_key()
    for _ in range(3):
        rate_limiter.check_rate_limit(a)
    rate_limiter.check_rate_limit(b)  # không bị ảnh hưởng bởi a


def test_bucket_key_does_not_contain_raw_api_key():
    key = _new_key()
    assert key not in rate_limiter._bucket_key(key)


def test_state_lives_in_redis_with_ttl():
    """State nằm trong Redis (stateless) và có TTL để tự dọn."""
    key = _new_key()
    rate_limiter.check_rate_limit(key)
    bucket = rate_limiter._bucket_key(key)
    assert _client.exists(bucket) == 1
    assert 0 < _client.ttl(bucket) <= rate_limiter.WINDOW_SECONDS
