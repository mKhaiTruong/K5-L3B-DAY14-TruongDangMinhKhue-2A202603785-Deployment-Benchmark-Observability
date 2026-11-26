"""Test metric agent_question_length_chars (Exercise 7.1)."""
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

import app as agent_app

client = TestClient(agent_app.app)


def _sample(name, labels=None):
    return REGISTRY.get_sample_value(name, labels or {}) or 0.0


def test_question_length_is_observed(monkeypatch):
    """Mỗi /ask ghi 1 giá trị độ dài câu hỏi vào histogram."""
    monkeypatch.setenv("MOCK_ERROR_RATE", "0")
    monkeypatch.setenv("MOCK_SLOW_RATE", "0")
    count0 = _sample("agent_question_length_chars_count")
    sum0 = _sample("agent_question_length_chars_sum")

    question = "x" * 57
    assert client.post("/ask", json={"question": question}).status_code == 200

    assert _sample("agent_question_length_chars_count") == count0 + 1
    assert _sample("agent_question_length_chars_sum") == sum0 + 57


def test_question_length_lands_in_right_bucket(monkeypatch):
    """Câu 57 ký tự nằm trong bucket le=100 nhưng không trong le=50."""
    monkeypatch.setenv("MOCK_ERROR_RATE", "0")
    monkeypatch.setenv("MOCK_SLOW_RATE", "0")
    le50 = _sample("agent_question_length_chars_bucket", {"le": "50.0"})
    le100 = _sample("agent_question_length_chars_bucket", {"le": "100.0"})

    client.post("/ask", json={"question": "y" * 57})

    assert _sample("agent_question_length_chars_bucket", {"le": "50.0"}) == le50
    assert _sample("agent_question_length_chars_bucket", {"le": "100.0"}) == le100 + 1


def test_metric_has_no_per_value_labels():
    """Không có label theo giá trị độ dài → cardinality cố định (8 bucket)."""
    buckets = [s for m in REGISTRY.collect() if m.name == "agent_question_length_chars"
               for s in m.samples if s.name.endswith("_bucket")]
    assert len(buckets) == 8  # 7 bucket + "+Inf"
