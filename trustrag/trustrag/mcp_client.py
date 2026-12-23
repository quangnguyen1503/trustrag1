"""Buổi 16. MCP Client dùng một phiên stdio cho nhiều lần gọi công cụ."""
import sys
import time
from pathlib import Path
from contextlib import asynccontextmanager, contextmanager
from datetime import timedelta

from anyio.from_thread import start_blocking_portal
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import retail
from .observability import current_trace_id

ALLOWED = {"get_order", "search_policy", "quote_return", "quote_exchange"}


@asynccontextmanager
async def connect(db, email):
    """Khởi động server bằng đúng Python của Host, bắt tay rồi đọc danh sách công cụ."""
    params = StdioServerParameters(command=sys.executable, cwd=str(retail.ROOT),
        args=["-X", "utf8", "-m", "trustrag.mcp_server", "--db", str(db.resolve()), "--email", email])
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=45)) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            yield session, {t.name: t for t in tools if t.name in ALLOWED}


class RetailClient:
    def __init__(self, portal, session, tools, observability_path):
        """Giữ kết nối đã mở và schema vừa khám phá."""
        self.portal, self.session, self.tools = portal, session, tools
        self.calls = []
        self.observability_path = observability_path

    def call(self, name, **args):
        """Chuyển lời gọi đồng bộ của LangGraph sang MCP bất đồng bộ."""
        if name not in self.tools:
            raise ValueError(f"Công cụ không được cấp quyền: {name}")
        if set(args) - self.tools[name].inputSchema["properties"].keys():
            raise ValueError("Tham số nằm ngoài schema của công cụ.")
        started = time.perf_counter()
        trace_id = current_trace_id.get()
        self.calls.append({"tool": name, "arguments": args})
        try:
            result = self.portal.call(self.session.call_tool, name, args)
        except Exception:
            # Ghi lại lỗi và thời lượng trước khi chuyển tiếp ngoại lệ cho Agent.
            if trace_id:
                from .observability import Observability
                Observability(self.observability_path).record(
                    "tool_call", trace_id=trace_id,
                    duration_ms=round((time.perf_counter() - started) * 1000, 2),
                    details={"tool": name, "status": "error"})
            raise
        if trace_id:
            from .observability import Observability
            Observability(self.observability_path).record(
                "tool_call", trace_id=trace_id,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                details={"tool": name, "status": "error" if result.isError else "ok"})
        if result.isError or not isinstance(result.structuredContent, dict):
            detail = getattr(result.content[0], "text", "") if result.content else ""
            raise ValueError(f"MCP {name} không trả được kết quả hợp lệ. {detail}")
        data = result.structuredContent
        if "error" in data:
            raise retail.RetailError(data["error"], data["message"], data.get("rule"))
        return data


@contextmanager
def open_client(db, email):
    """Portal chạy vòng lặp async ở luồng riêng và đóng server khi ra khỏi with."""
    with start_blocking_portal() as portal:
        with portal.wrap_async_context_manager(connect(db, email)) as (session, tools):
            db_path = Path(db)
            observability_path = db_path.with_name(db_path.stem + ".observability.sqlite3")
            yield RetailClient(portal, session, tools, observability_path)
