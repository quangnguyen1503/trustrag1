"""Buổi 19. Kiểm tra trace, thống kê và không ghi nội dung nhạy cảm."""
import json

from trustrag.observability import Observability, current_trace_id


def test_summary_and_trace_share_request_id(tmp_path):
    store = Observability(tmp_path / "metrics.sqlite3")
    token = current_trace_id.set("a" * 32)
    try:
        store.record("tool_call", duration_ms=12.5, details={"tool": "get_order", "status": "ok"})
        store.record("http_request", duration_ms=25, details={"path": "/api/chat", "status": 200})
    finally:
        current_trace_id.reset(token)

    assert store.summary() == {"requests": 1, "errors": 0, "average_latency_ms": 25.0, "tool_calls": 1}
    events = store.trace("a" * 32)
    assert [event["event_type"] for event in events] == ["tool_call", "http_request"]
    assert events[0]["details"]["tool"] == "get_order"


def test_trace_does_not_store_question(tmp_path):
    store = Observability(tmp_path / "metrics.sqlite3")
    store.record("http_request", trace_id="b" * 32,
                 details={"path": "/api/chat", "status": 200})
    assert "question" not in json.dumps(store.trace("b" * 32))
