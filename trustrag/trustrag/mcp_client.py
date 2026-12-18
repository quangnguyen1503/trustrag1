"""Buổi 16. MCP Client dùng một phiên stdio cho nhiều lần gọi công cụ."""
import sys
from contextlib import asynccontextmanager, contextmanager
from datetime import timedelta

from anyio.from_thread import start_blocking_portal
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from . import retail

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
    def __init__(self, portal, session, tools):
        """Giữ kết nối đã mở và schema vừa khám phá."""
        self.portal, self.session, self.tools = portal, session, tools
        self.calls = []

    def call(self, name, **args):
        """Chuyển lời gọi đồng bộ của LangGraph sang MCP bất đồng bộ."""
        if name not in self.tools:
            raise ValueError(f"Công cụ không được cấp quyền: {name}")
        if set(args) - self.tools[name].inputSchema["properties"].keys():
            raise ValueError("Tham số nằm ngoài schema của công cụ.")
        self.calls.append({"tool": name, "arguments": args})
        result = self.portal.call(self.session.call_tool, name, args)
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
            yield RetailClient(portal, session, tools)
