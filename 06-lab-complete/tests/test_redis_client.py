"""Test redis_healthy() trả đúng khi Redis sống / chết."""
import redis

from app import redis_client


class _FakeRedis:
    """Giả lập client Redis: PING thành công."""

    def ping(self):
        return True


def test_healthy_when_ping_ok(monkeypatch):
    """PING thành công thì trả True."""
    monkeypatch.setattr(redis_client, "r", _FakeRedis())
    assert redis_client.redis_healthy() is True


def test_unhealthy_when_redis_down(monkeypatch):
    """Không kết nối được (cổng không có Redis) thì trả False, không raise."""
    dead = redis.Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2)
    monkeypatch.setattr(redis_client, "r", dead)
    assert redis_client.redis_healthy() is False
