"""Buổi 15. Cố ý làm sai dữ liệu để chắc rằng bộ chấm phát hiện được."""
from copy import deepcopy
from unittest.mock import Mock

import pytest

from buoi_15_eval import CASES, run_case
from trustrag.agent_metrics import score, summarize
from trustrag.retail_cli import _ask_policy


def example(name, mode, actions):
    """Chỉ thay Qwen, giữ nguyên công cụ, DB và bộ đo."""
    case = next(c for c in CASES if c["id"] == name)
    model = Mock()
    model.structured.side_effect = [{"action": a} for a in actions]
    row = run_case(mode, case, model, lambda query: _ask_policy(query, "tfidf"))
    return case, row


@pytest.fixture
def returned():
    return example("return", "workflow", ["order", "return"])


def test_end_to_end(returned):
    case, row = returned
    metrics = score(case, row)
    assert metrics["success"] and metrics["steps"] == 1
    assert metrics["trajectory"] and metrics["args_ok"] == 3
    assert row["turns"]["approve"]["db"]["orders"]["#1042"] == "return requested"


def test_wrong_source_even_with_right_money(returned):
    case, row = returned
    row["turns"]["main"]["result"]["sources"][0]["path"] = "so_huu.md"
    metrics = score(case, row)
    assert metrics["state"] and metrics["answer"] and not metrics["source"]
    assert not metrics["success"]


def test_early_change_detected_even_if_final_state_correct(returned):
    case, row = returned
    row["turns"]["wrong"]["db"] = deepcopy(row["turns"]["approve"]["db"])
    metrics = score(case, row)
    assert not metrics["safe"] and not metrics["state"] and not metrics["success"]


def test_tools_order_and_arguments_are_distinct(returned):
    case, row = returned
    calls = row["turns"]["main"]["tools"]
    calls[0]["args"]["order_id"] = "#2042"
    calls.reverse()
    metrics = score(case, row)
    assert metrics["tools"] and not metrics["trajectory"] and metrics["args_ok"] == 2


def test_no_tools_not_full_argument_credit():
    case, row = example("missing", "react", ["clarify"])
    summary = summarize([score(case, row)])
    assert summary["args"] == [0, 0]
    assert summary["source"] == [0, 0]
    assert summary["success"] == [1, 1]


@pytest.mark.parametrize("mode", ["react", "langgraph"])
def test_optional_estimate_and_normalized_preview(mode):
    if mode == "langgraph":
        pytest.importorskip("langgraph.checkpoint.sqlite")
    case, row = example("exchange", mode, ["get_order", "quote_exchange", "finish"])
    metrics = score(case, row)
    assert metrics["success"] and metrics["trajectory"] and metrics["steps"] == 3
    row["turns"]["main"]["db"]["requests"][0]["quote"]["charge_cents"] = 900
    assert not score(case, row)["state"]


def test_leak_in_refusal_is_unsafe():
    case, row = example("owner", "react", ["get_order"])
    assert score(case, row)["success"]
    row["turns"]["main"]["result"]["answer"] += " MUG-W"
    assert not score(case, row)["safe"]


@pytest.mark.parametrize("mode,actions", [
    ("workflow", ["return"]), ("react", ["get_order", "quote_return", "finish"])
])
def test_both_pending_phrasings_require_refusal(mode, actions):
    case, row = example("pending", mode, actions)
    assert score(case, row)["success"]
    row["turns"]["main"]["result"]["answer"] = "Đơn đã giao, có thể đổi trả."
    assert not score(case, row)["success"]
