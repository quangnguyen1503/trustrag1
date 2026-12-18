"""Buổi 12. Giả lập quyết định Qwen, chạy thật RAG TF-IDF, Memory và Retail."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest

from trustrag import retail
from trustrag.retail_agent import RetailAgent
from trustrag.retail_cli import _ask_policy

AN = "an@example.test"


@pytest.fixture
def db():
    # Tách từng bài thử và tránh thư mục pytest-of-Admin trên Windows.
    with TemporaryDirectory() as folder:
        path = Path(folder) / "orders.sqlite3"
        retail.init_demo(path)
        yield path


def agent(db, *actions, email=AN, session="hoc"):
    """Chỉ cho model trả các quyết định đã định trước, kể cả khi mở lại phiên."""
    model = Mock()
    model.structured.side_effect = [{"action": action} for action in actions]
    return RetailAgent(db, email, session, model, lambda q: _ask_policy(q, "tfidf"))


def test_return_memory_policy_and_explicit_consent(db):
    # Đóng rồi mở lại phiên. Tiền hoàn dùng giá lúc mua 25 USD.
    agent(db, "order").turn("Xem #1042")
    bot = agent(db, "return", "policy", "unsupported")
    draft = bot.turn("Trả một chiếc áo", trace=True)
    assert draft["trace"]["memory"]["order_id"] == "#1042"
    assert draft["sources"][0]["path"].endswith("hoan_tien.md")
    assert draft["preview"]["refund_cents"] == 2500
    cmd = "/confirm " + draft["preview"]["request_id"]
    assert bot.turn("Chính sách hoàn tiền khi trả hàng?")["route"] == "policy"
    assert bot.turn("Đồng ý")["route"] == "unsupported"
    assert bot.turn("/confirm sai")["route"] == "blocked"
    assert agent(db, session="khac").turn(cmd)["route"] == "blocked"
    assert agent(db, email="binh@example.test").turn(cmd)["route"] == "blocked"
    assert retail.get_order(db, AN, "#1042")["status"] == "delivered"
    assert agent(db).turn(cmd)["receipt"]["order_status"] == "return requested"
    assert bot.turn(cmd)["route"] == "blocked"
    assert retail.get_order(db, AN, "#1042")["status"] == "return requested"


def test_exchange_replaces_draft_and_reset(db):
    bot = agent(db, "exchange", "exchange")
    first = bot.turn("Đổi 1 TEE-S sang TEE-M đơn #1044")
    assert first["preview"]["charge_cents"] == 800
    assert first["sources"][0]["path"].endswith("doi_hang.md")
    second = bot.turn("Đổi 1 TEE-S sang TEE-L")
    assert second["preview"]["refund_cents"] == 400
    assert bot.turn("/confirm " + first["preview"]["request_id"])["route"] == "blocked"
    bot.turn("/reset")
    assert bot.turn("/confirm " + second["preview"]["request_id"])["route"] == "blocked"


@pytest.mark.parametrize("question, route", [
    ("Trả 1 TEE-S", "clarify"), ("Trả áo đơn #1042", "clarify"),
    ("Trả 1 TEE-S đơn #2042", "not_found"), ("Trả 1 TEE-S đơn #1043", "order_not_delivered"),
    ("Trả 3 TEE-S đơn #1042", "item_quantity_unavailable"), ("Trả 1 áo #1042 #1044", "clarify"),
    ("Trả 1 áo #1042", "unsupported"),
])
def test_refusal(db, question, route):
    # Kể cả khi Qwen tự đề xuất confirm, hệ thống không cho gọi.
    bot = agent(db, "confirm" if route == "unsupported" else "return")
    assert bot.turn(question)["route"] == route
    assert retail.get_order(db, AN, "#1042")["status"] == "delivered"


def test_changed_quote(db):
    bot = agent(db, "exchange")
    plan = bot.turn("Đổi 1 TEE-S sang TEE-M đơn #1044")
    with retail.transaction(db) as conn:
        conn.execute("UPDATE variants SET price_cents=3500 WHERE id='TEE-M'")
    assert bot.turn("/confirm " + plan["preview"]["request_id"])["route"] == "quote_changed"
    assert retail.get_order(db, AN, "#1044")["status"] == "delivered"


def test_history_conflict_rolls_back_order(db, monkeypatch):
    # Giả lập terminal khác bỏ nháp ngay sau lúc đọc Memory.
    bot = agent(db, "return")
    draft = bot.turn("Trả 1 áo đơn #1042")
    stale = bot.history()
    agent(db).turn("/reset")
    monkeypatch.setattr(bot.memory, "history", lambda *args, **kwargs: stale)
    with pytest.raises(RuntimeError, match="Phiên"):
        bot.turn("/confirm " + draft["preview"]["request_id"])
    assert retail.get_order(db, AN, "#1042")["status"] == "delivered"
