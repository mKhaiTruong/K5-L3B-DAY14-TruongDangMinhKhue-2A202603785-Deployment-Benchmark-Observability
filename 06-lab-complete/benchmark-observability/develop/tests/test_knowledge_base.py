"""Tests for the KNOWLEDGE_BASE entries added to fix golden cases security-02 and scaling-03."""

import json
import sys
from pathlib import Path

import pytest

DEVELOP_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEVELOP_DIR))

from utils.mock_llm import _compose_answer, retrieve_context  # noqa: E402

GOLDEN = DEVELOP_DIR / "eval" / "golden_dataset.jsonl"


def _load_case(case_id: str) -> dict:
    """Return the golden dataset case with the given id."""
    for line in GOLDEN.read_text(encoding="utf-8").splitlines():
        if line.strip():
            case = json.loads(line)
            if case["id"] == case_id:
                return case
    raise KeyError(case_id)


@pytest.mark.parametrize("case_id", ["security-02", "scaling-03"])
def test_previously_failing_case_retrieves_all_expected_keywords(case_id):
    case = _load_case(case_id)
    context = retrieve_context(case["question"])
    assert context, "no document retrieved"
    doc = context[0].lower()
    missing = [kw for kw in case["expected_keywords"] if kw.lower() not in doc]
    assert missing == []


def test_every_golden_case_answer_contains_all_expected_keywords():
    for line in GOLDEN.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        answer = _compose_answer(case["question"], retrieve_context(case["question"])).lower()
        missing = [kw for kw in case["expected_keywords"] if kw.lower() not in answer]
        assert missing == [], f"{case['id']} missing {missing}"
