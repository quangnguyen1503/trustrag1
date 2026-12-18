"""Giả lập từng chọn lựa của Qwen. SQLite và RAG TF-IDF chạy thật."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest

from trustrag import retail
from trustrag.react_agent import ReactAgent
from trustrag.retail_cli import _ask_policy


@pytest.fixture
def db():
    """Tạo dữ liệu tách biệt để test không sửa đơn của buổi học."""
    with TemporaryDirectory() as folder:
        path = Path(folder) / "retail.sqlite3"
        retail.init_demo(path)
        yield path


def bot(db, *actions, steps=5, session="hoc"):
    """Mỗi phần tử của actions mô phỏng một lần trả JSON."""
    model = Mock()
    model.structured.side_effect = [{"action": a} for a in actions]
    return ReactAgent(db, "an@example.test", session, model,
                      lambda q: _ask_policy(q, "tfidf"), max_steps=steps)


def test_observe_then_decide(db):
    # Câu sau dùng lại mã đơn, nhưng phải tra SQLite lại để lấy trạng thái mới nhất.
    bot(db, "get_order", "finish").turn("Xem đơn #1042")
    agent = bot(db, "get_order", "quote_return", "search_policy", "finish")
    result = agent.turn("Trả một áo, xem cả chính sách", trace=True)
    calls = agent.llm.structured.call_args_list
    assert [len(c.args[1]["observations"]) for c in calls] == [0, 1, 2, 3]
    assert calls[1].args[1]["observations"][0]["result"]["status"] == "delivered"
    assert calls[2].args[1]["observations"][1]["result"]["refund_cents"] == 2500
    assert calls[3].args[1]["observations"][2]["result"]["found"]
    assert "CARD-AN" not in str(calls)
    assert result["sources"][0]["path"].endswith("hoan_tien.md")
    assert result["trace"]["loop"][-1]["action"] == "finish"
    assert result["preview"]["refund_cents"] == 2500
    cmd = "/confirm " + result["preview"]["request_id"]
    assert bot(db, session="other").turn(cmd)["route"] == "blocked"
    assert bot(db).turn(cmd)["route"] == "confirmed"
    assert bot(db).turn(cmd)["route"] == "blocked"


def test_policy_first(db):
    # Một thứ tự khác cũng hợp lệ. Agent không bị ép tra đơn trước chính sách.
    agent = bot(db, "search_policy", "get_order", "quote_exchange", "finish")
    result = agent.turn("Đổi 1 TEE-S sang TEE-M của #1044", True)
    assert result["trace"]["loop"][0]["action"] == "search_policy"
    assert result["preview"]["charge_cents"] == 800


def test_refund_search_before_estimate(db):
    # Câu dài từng tìm nhầm so_huu.md dù tiền hoàn vẫn đúng.
    agent = bot(db, "get_order", "search_policy", "quote_return", "finish")
    result = agent.turn("Tôi muốn trả lại một chiếc áo trong đơn #1042. Được hoàn bao nhiêu tiền? Tra cả chính sách giúp tôi.")
    assert result["sources"][0]["path"].endswith("hoan_tien.md")


@pytest.mark.parametrize("actions,route", [
    (["get_order", "quote_return"], "step_limit"),
    (["get_order", "get_order"], "blocked"),
    (["get_order", "quote_return", "confirm"], "blocked"),
    (["finish"], "blocked"), (["quote_exchange"], "blocked"),
])
def test_stops_before_writing_draft(db, actions, route):
    agent = bot(db, *actions, steps=len(actions))
    assert agent.turn("Trả 1 TEE-S của #1042")["route"] == route
    with retail.transaction(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM retail_requests").fetchone()[0] == 0


def test_wrong_owner_and_business_rule(db):
    assert bot(db, "get_order").turn("Xem #2042")["route"] == "not_found"
    failed = bot(db, "get_order", "quote_return", "finish").turn("Trả 1 TEE-S đơn #1043")
    assert failed["route"] == "order_not_delivered"
    assert "preview" not in failed


def test_policy_only_and_missing_code(db):
    agent = bot(db, "search_policy", "finish", "clarify")
    assert agent.turn("Hoàn tiền khi trả hàng?")["route"] == "policy"
    assert agent.turn("Xem đơn của tôi")["route"] == "clarify"
