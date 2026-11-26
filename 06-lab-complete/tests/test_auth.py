"""Test verify_api_key: thiếu / sai / đúng key."""
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import auth

_app = FastAPI()


@_app.get("/protected")
def _protected(key: str = Depends(auth.verify_api_key)):
    return {"key_len": len(key)}


client = TestClient(_app)


@pytest.fixture(autouse=True)
def _set_key(monkeypatch):
    """Đặt AGENT_API_KEY cố định cho mọi test."""
    monkeypatch.setattr(auth.settings, "agent_api_key", "test-key-123")


def test_missing_key_returns_401():
    assert client.get("/protected").status_code == 401


def test_wrong_key_returns_401():
    assert client.get("/protected", headers={"X-API-Key": "wrong"}).status_code == 401


def test_non_ascii_key_returns_401_not_500():
    """Header có ký tự ngoài ASCII vẫn phải 401, không được crash 500."""
    r = client.get("/protected", headers={"X-API-Key": "khóa-é".encode("latin-1")})
    assert r.status_code == 401


def test_correct_key_returns_200():
    r = client.get("/protected", headers={"X-API-Key": "test-key-123"})
    assert r.status_code == 200
    assert r.json() == {"key_len": len("test-key-123")}


def test_empty_server_key_rejects_everything(monkeypatch):
    """Server chưa cấu hình AGENT_API_KEY thì chặn hết (fail closed)."""
    monkeypatch.setattr(auth.settings, "agent_api_key", "")
    assert client.get("/protected", headers={"X-API-Key": ""}).status_code == 401
