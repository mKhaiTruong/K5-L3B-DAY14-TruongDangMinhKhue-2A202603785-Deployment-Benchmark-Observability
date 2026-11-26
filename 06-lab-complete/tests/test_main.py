"""Test end-to-end các endpoint của main.py (Redis thật ở TEST_REDIS_URL)."""
import json
import logging
import os
import uuid

import pytest
import redis
from fastapi.testclient import TestClient

from app import cost_guard, main, rate_limiter, redis_client

TEST_REDIS_URL = os.getenv("TEST_REDIS_URL", "redis://127.0.0.1:6390/0")
_client = redis.Redis.from_url(TEST_REDIS_URL, decode_responses=True, socket_connect_timeout=1)
_dead = redis.Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2, socket_timeout=0.2)

try:
    _client.ping()
    _REDIS_UP = True
except redis.RedisError:
    _REDIS_UP = False

pytestmark = pytest.mark.skipif(not _REDIS_UP, reason=f"cần Redis ở {TEST_REDIS_URL}")


def _point_redis(monkeypatch, client):
    for module in (redis_client, rate_limiter, cost_guard, main):
        monkeypatch.setattr(module, "r", client)


@pytest.fixture()
def api(monkeypatch):
    """App với Redis test, key ngẫu nhiên, limit 3/phút, budget lớn."""
    key = "test-" + uuid.uuid4().hex
    _point_redis(monkeypatch, _client)
    monkeypatch.setattr(main.settings, "agent_api_key", key)
    monkeypatch.setattr(main.settings, "rate_limit_per_minute", 3)
    monkeypatch.setattr(main.settings, "daily_budget_usd", 1000.0)
    with TestClient(main.app, raise_server_exceptions=False) as c:
        yield c, key


def _ask(c, key=None, body=None):
    headers = {"X-API-Key": key} if key else {}
    return c.post("/ask", json=body or {"question": "What is deployment?"}, headers=headers)


def test_health_and_ready_ok(api):
    c, _ = api
    assert c.get("/health").status_code == 200
    assert c.get("/ready").status_code == 200


def test_ask_requires_key(api):
    c, key = api
    assert _ask(c).status_code == 401
    assert _ask(c, "wrong").status_code == 401
    r = _ask(c, key)
    assert r.status_code == 200
    assert r.json()["answer"]


def test_ask_accepts_extra_user_id(api):
    c, key = api
    assert _ask(c, key, {"question": "Hi", "user_id": "prod-check"}).status_code == 200


def test_rate_limit_429_with_retry_after(api):
    c, key = api
    codes = [_ask(c, key).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert "retry-after" in {h.lower() for h in _ask(c, key).headers}


def test_budget_402(api, monkeypatch):
    c, key = api
    monkeypatch.setattr(main.settings, "rate_limit_per_minute", 1000)
    monkeypatch.setattr(main.settings, "daily_budget_usd", 0.000001)
    codes = [_ask(c, key).status_code for _ in range(5)]
    assert 402 in codes


def test_bad_input_returns_422_without_traceback(api):
    c, key = api
    r = _ask(c, key, {"question": ""})
    assert r.status_code == 422
    assert "Traceback" not in r.text


def test_redis_down_health_200_ready_503_ask_503(monkeypatch):
    """Redis chết: /health vẫn 200, /ready 503, /ask 503 (không phải 500)."""
    _point_redis(monkeypatch, _dead)
    monkeypatch.setattr(main.settings, "agent_api_key", "k")
    with TestClient(main.app, raise_server_exceptions=False) as c:
        assert c.get("/health").status_code == 200
        assert c.get("/ready").status_code == 503
        r = _ask(c, "k")
        assert r.status_code == 503
        assert "Traceback" not in r.text


def test_logs_are_valid_json(api):
    c, key = api
    record = logging.LogRecord("agent", logging.INFO, __file__, 0, "request", None, None)
    record.fields = {"path": "/ask", "status": 200, "ms": 1.5, "note": 'quote " and ý'}
    line = main.JsonFormatter().format(record)
    data = json.loads(line)
    assert data["event"] == "request" and data["status"] == 200
