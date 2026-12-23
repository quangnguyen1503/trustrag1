"""Buổi 19. Nhật ký vận hành cục bộ cho các request và công cụ của Agent."""
import contextvars
import json
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path

# ContextVar giữ trace_id riêng cho mỗi request, kể cả khi request chạy trong thread.
current_trace_id = contextvars.ContextVar("trustrag_trace_id", default=None)


class Observability:
    """Ghi sự kiện JSON vào SQLite và cung cấp số liệu tổng hợp để học tập."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trace_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                duration_ms REAL,
                details TEXT NOT NULL DEFAULT '{}'
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS events_trace ON events(trace_id, id)")

    def record(self, event_type, *, trace_id=None, duration_ms=None, details=None):
        """Lưu một mốc request/công cụ. Không ghi câu hỏi hoặc dữ liệu đơn hàng."""
        trace_id = trace_id or current_trace_id.get() or uuid.uuid4().hex
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("INSERT INTO events(trace_id,event_type,duration_ms,details) VALUES(?,?,?,?)",
                       (trace_id, event_type, duration_ms,
                        json.dumps(details or {}, ensure_ascii=False)))
        return trace_id

    def summary(self):
        """Tổng hợp request đã kết thúc, lỗi và thời gian phản hồi trung bình."""
        with closing(sqlite3.connect(self.path)) as db, db:
            requests = db.execute("SELECT COUNT(*), COALESCE(SUM(json_extract(details,'$.status') >= 400),0), COALESCE(AVG(duration_ms),0) FROM events WHERE event_type='http_request'").fetchone()
            tools = db.execute("SELECT COUNT(*) FROM events WHERE event_type='tool_call'").fetchone()[0]
        return {"requests": requests[0], "errors": requests[1],
                "average_latency_ms": round(requests[2], 2), "tool_calls": tools}

    def trace(self, trace_id):
        """Trả timeline theo trace_id để lần theo một request từ API tới tool."""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT event_type,created_at,duration_ms,details FROM events WHERE trace_id=? ORDER BY id", (trace_id,)).fetchall()
        return [{**dict(row), "details": json.loads(row["details"])} for row in rows]


class TraceMiddleware:
    """ASGI middleware đo toàn bộ response body, kể cả thời gian SSE truyền xong."""

    def __init__(self, app, store):
        self.app, self.store = app, store

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        trace_id = uuid.uuid4().hex
        token = current_trace_id.set(trace_id)
        started = time.perf_counter()
        status = 500

        async def traced_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers", []))
                headers.append((b"x-trace-id", trace_id.encode("ascii")))
                message["headers"] = headers
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                duration = round((time.perf_counter() - started) * 1000, 2)
                self.store.record("http_request", trace_id=trace_id, duration_ms=duration,
                                  details={"method": scope["method"], "path": scope["path"], "status": status})
        try:
            await self.app(scope, receive, traced_send)
        finally:
            current_trace_id.reset(token)
