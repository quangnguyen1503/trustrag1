"""Buổi 14. SQLite và LangGraph chạy thật. Mock thay quyết định của Qwen."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest

pytest.importorskip("langgraph.checkpoint.sqlite")
from trustrag import retail
from trustrag.graph_agent import GraphAgent
from trustrag.retail_cli import _ask_policy

AN = "an@example.test"


@pytest.fixture
def db():
    """Mỗi ca có DB nghiệp vụ và checkpoint riêng."""
    with TemporaryDirectory() as folder:
        path = Path(folder) / "retail.sqlite3"
        retail.init_demo(path)
        yield path


def agent(db, *actions, email=AN, session="learn", limit=5):
    """Không truyền action khi resume để bắt lỗi gọi lại model."""
    llm = Mock()
    llm.structured.side_effect = [{"action": action} for action in actions]
    return GraphAgent(db, email, session, llm, lambda q: _ask_policy(q, "tfidf"), max_steps=limit)


def test_resume_after_restart(db):
    # Mỗi lần gọi agent() tạo đối tượng mới, chỉ file SQLite được dùng lại.
    agent(db, "get_order", "finish").turn("Xem đơn #1042")
    bot = agent(db, "get_order", "search_policy", "quote_return", "finish")
    draft = bot.turn("Trả 1 áo được hoàn bao nhiêu?", True)
    assert draft["route"] == "awaiting_confirmation"
    assert draft["trace"]["nodes"] == ["prepare"] + ["decide", "tool"] * 3 + ["decide","save_turn","approval:pause"]
    assert draft["sources"][0]["path"].endswith("hoan_tien.md")
    assert draft["preview"]["refund_cents"] == 2500
    cmd = "/confirm " + draft["preview"]["request_id"]
    assert agent(db).turn("/status")["preview"] == draft["preview"]
    assert agent(db, email="binh@example.test").turn(cmd)["route"] == "blocked"
    assert agent(db, session="other").turn(cmd)["route"] == "blocked"
    for text in ("đồng ý", "/confirm sai", "Xem #1044"):
        assert agent(db).turn(text)["route"] == "blocked"
    assert retail.get_order(db, AN, "#1042")["status"] == "delivered"
    receipt = agent(db).turn(cmd, True)
    assert receipt["route"] == "confirmed"
    assert not receipt["trace"]["interrupted"]
    assert agent(db).turn(cmd)["route"] == "blocked"
    assert agent(db).turn("/status")["route"] == "idle"
    with retail.transaction(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM retail_requests").fetchone()[0] == 1
    assert retail.get_order(db, AN, "#1042")["status"] == "return requested"


@pytest.mark.parametrize("cancel", [True, False])
def test_exchange_reset_or_changed_price(db, cancel):
    draft = agent(db, "get_order", "quote_exchange", "finish").turn("Đổi 1 TEE-S sang TEE-M đơn #1044")
    cmd = "/confirm " + draft["preview"]["request_id"]
    if cancel:
        assert agent(db).turn("/reset")["route"] == "reset"
    else:
        with retail.transaction(db) as conn:
            conn.execute("UPDATE variants SET price_cents=3500 WHERE id='TEE-M'")
        assert agent(db).turn(cmd)["route"] == "quote_changed"
    assert agent(db).turn(cmd)["route"] == "blocked"
    assert retail.get_order(db, AN, "#1044")["status"] == "delivered"


@pytest.mark.parametrize("question,actions,route", [
    ("Xem #2042", ["get_order"], "not_found"),
    ("Xem #1042", ["get_order"], "step_limit"),
    ("Xem #1042", ["confirm"], "blocked"),
    ("Trả 1 TEE-S đơn #1043", ["get_order", "quote_return", "finish"], "order_not_delivered"),
    ("Hoàn tiền khi trả hàng?", ["search_policy","finish"], "policy"),
])
def test_graph_stops(db, question, actions, route):
    result = agent(db, *actions, limit=len(actions)).turn(question, True)
    assert result["route"] == route
    assert not result["trace"]["interrupted"]
    assert "preview" not in result
