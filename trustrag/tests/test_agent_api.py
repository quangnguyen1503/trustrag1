"""Buổi 17. HTTP qua TestClient với SQLite, LangGraph, MCP thật và Qwen giả lập."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("mcp")
pytest.importorskip("langgraph.checkpoint.sqlite")
from fastapi.testclient import TestClient

from trustrag import retail
from trustrag.agent_api import create_app, EMAIL


@pytest.fixture(scope="module")
def server():
    """Dùng một server trong module, mỗi bài dùng mã phiên và đơn phù hợp."""
    with TemporaryDirectory() as folder:
        db = Path(folder) / "demo.sqlite3"
        model = Mock()
        with TestClient(create_app(db, model)) as client:
            yield client, model, db


def plan(model, *actions):
    """Chọn công cụ theo kịch bản để test không cần trọng số GGUF."""
    model.structured.side_effect = [{"action": action} for action in actions]


def test_docs_and_health(server):
    client, _, _ = server
    assert len(client.get("/health").json()["tools"]) == 4
    assert client.get("/docs").status_code == 200
    assert "/api/returns/confirm" in client.get("/openapi.json").json()["paths"]


@pytest.mark.parametrize("body", [
    {"question": "  "}, {"question": "x" * 501}, {"question": " /reset"},
    {"question": "/confirm " + "a" * 32}, {"question": "Xem #1042", "email": "binh@example.test"},
    {"session_id": "hai từ", "question": "Xem #1042"}
])
def test_validation_before_llm(server, body):
    client, model, _ = server
    before = model.structured.call_count
    assert client.post("/api/chat", json={"session_id": "validation", **body}).status_code == 422
    assert model.structured.call_count == before


def test_return_and_history(server):
    client, model, db = server
    plan(model, "get_order", "finish", "get_order", "search_policy", "quote_return", "finish")
    session = {"session_id": "an17"}
    url = "/api/sessions/an17"
    order = client.post("/api/chat", json={**session, "question": "Xem đơn #1042"}).json()
    assert order["route"] == "order" and "trace" not in order
    result = client.post("/api/chat", json={**session, "question": "Trả 1 áo, hoàn bao nhiêu?", "trace": True}).json()
    assert result["route"] == "awaiting_confirmation"
    assert result["preview"]["refund_cents"] == 2500
    assert len(result["trace"]["mcp_calls"]) == 3
    assert "/confirm" not in result["answer"]
    assert client.get(url + "/status").json()["preview"] == result["preview"]
    assert client.get("/api/sessions/other/history").json() == []
    endpoint = "/api/returns/confirm"
    data = dict(session, request_id=result["preview"]["request_id"])
    for consent in ({}, {"approved": False}, {"approved": "true"}, {"approved": 1}):
        assert client.post(endpoint, json={**data, **consent}).status_code == 422
    data["approved"] = True
    for change in ({"session_id": "other"}, {"request_id": "0" * 32}):
        assert client.post(endpoint, json={**data, **change}).status_code == 409
    assert retail.get_order(db, EMAIL, "#1042")["status"] == "delivered"
    assert client.post(endpoint, json=data).json()["receipt"]["order_status"] == "return requested"
    assert client.post(endpoint, json=data).status_code == 409
    assert client.get(url + "/status").json()["route"] == "idle"
    history = client.get(url + "/history").json()
    assert [r["route"] for r in history] == ["order", "preview", "confirmed"]
    assert "standalone" not in history[0]


def test_reset_exchange(server):
    client, model, db = server
    plan(model, "get_order", "quote_exchange", "finish")
    out = client.post("/api/chat", json={"session_id":"ex","question":"Đổi 1 TEE-S sang TEE-M đơn #1044"}).json()
    assert out["preview"]["charge_cents"] == 800
    assert client.post("/api/sessions/ex/reset").json()["route"] == "reset"
    assert client.get("/api/sessions/ex/status").json()["route"] == "idle"
    assert retail.get_order(db, EMAIL, "#1044")["status"] == "delivered"


def test_refuse_other_owner_and_pending(server):
    client, model, _ = server
    plan(model, "get_order", "get_order", "quote_return", "finish")
    assert client.post("/api/chat", json={"session_id":"a", "question":"Xem #2042"}).status_code == 404
    assert client.post("/api/chat", json={"session_id":"b", "question":"Trả 1 TEE-S đơn #1043"}).status_code == 409


def events(response):
    """Đọc các khối SSE, bỏ dòng giữ kết nối và giải mã JSON tiếng Việt."""
    assert response.headers["content-type"].startswith("text/event-stream")
    return [(lines[0][7:], json.loads(lines[1][6:]))
            for block in response.text.strip().split("\n\n")
            if (lines := block.splitlines()) and lines[0].startswith("event: ")]


def test_chat_page(server):
    client, _, _ = server
    assert "Trợ lý đổi trả" in client.get("/").text
    assert "/api/chat/stream" in client.get("/ui/chat.js").text
    assert client.get("/ui/style.css").status_code == 200


def test_stream_events_and_resume(server):
    client, model, _ = server
    plan(model, "get_order", "quote_exchange", "finish")
    response = client.post("/api/chat/stream", json={"session_id":"stream", "question":"Đổi 1 TEE-S sang TEE-M đơn #1044"})
    frames = events(response)
    assert frames[0][0] == "start" and frames[-1][0] == "result"
    steps = [data for name, data in frames if name == "step"]
    assert [s["node"] for s in steps] == ["prepare","decide","tool","decide","tool","decide","save_turn"]
    assert [s["action"] for s in steps if s.get("ok")] == ["get_order","quote_exchange"]
    out = frames[-1][1]
    assert "trace" not in out and out["preview"]["charge_cents"] == 800
    assert client.get("/api/sessions/stream/status").json()["preview"] == out["preview"]
    assert client.post("/api/sessions/stream/reset").json()["route"] == "reset"


def test_stream_refusal_and_validation(server):
    client, model, _ = server
    plan(model, "get_order")
    response = client.post("/api/chat/stream", json={"session_id":"other18", "question":"Xem #2042"})
    frames = events(response)
    assert frames[-1][0] == "error" and frames[-1][1]["status"] == 404
    assert frames[-2][1]["node"] == "save_turn"
    assert not next(s["ok"] for name,s in frames if s.get("node") == "tool")
    assert client.post("/api/chat/stream", json={"session_id":"other18", "question":"/confirm sai"}).status_code == 422
