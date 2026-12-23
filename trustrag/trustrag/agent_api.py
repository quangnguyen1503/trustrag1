"""Buổi 17. REST API cục bộ cho một tài khoản Retail mẫu, chạy một worker."""
import os
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from . import retail
from .local_llm import LocalLLM
from .mcp_agent import make_agent
from .mcp_client import open_client
from .chat_stream import stream_chat
from .observability import Observability, TraceMiddleware

SessionId = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
RequestId = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
EMAIL = "an@example.test"


class SessionInput(BaseModel):
    """Từ chối trường thừa như email hoặc đường dẫn database do client tự gửi."""
    model_config = ConfigDict(extra="forbid")
    session_id: SessionId = Field(examples=["hoc17"])


class ChatInput(SessionInput):
    question: str = Field(min_length=1, max_length=500, examples=["Xem đơn #1042"])
    trace: StrictBool = False

    @field_validator("question")
    @classmethod
    def check_question(cls, value):
        """Chat chỉ nhận câu tự nhiên. Không cho đi vòng qua lệnh /confirm của CLI."""
        text = value.strip()
        if not text or text.startswith("/"):
            raise ValueError("Hãy gửi câu hỏi tự nhiên và dùng endpoint riêng cho lệnh điều khiển.")
        return text


class ConfirmInput(SessionInput):
    request_id: RequestId
    approved: StrictBool

    @field_validator("approved")
    @classmethod
    def require_consent(cls, value):
        """Chỉ nhận đúng giá trị boolean true sau khi người dùng xem bản nháp."""
        if not value:
            raise ValueError("Cần đồng ý rõ ràng để xác nhận.")
        return value


class Quote(BaseModel):
    """Tiền tính bằng cent. Dùng cùng cấu trúc cho bản xem trước và biên nhận."""
    request_id: RequestId
    request_status: str
    action: str
    order_id: str
    order_status: str
    expected_status: str
    items: list[dict]
    payment_method: dict
    currency: str
    refund_cents: int
    charge_cents: int
    confirmed_at: str | None = None


class Answer(BaseModel):
    session_id: str
    route: str
    answer: str
    sources: list[dict] = Field(default_factory=list)
    policy: str | None = None
    preview: Quote | None = None
    receipt: Quote | None = None
    trace: dict | None = None


class HistoryItem(BaseModel):
    """Chỉ trả các trường hội thoại. Không gửi JSON trạng thái nội bộ cho client."""
    question: str
    answer: str
    route: str
    created_utc: str
    sources: list[dict]


def http_answer(text):
    """Bỏ hướng dẫn gõ lệnh CLI. API có request_id riêng trong preview."""
    return text.split(" Nếu đồng ý, nhập /confirm ")[0]


class AgentService:
    def __init__(self, db, client, model):
        """Dùng chung model và phiên MCP, xử lý tuần tự để không trộn trace hai yêu cầu."""
        self.db, self.client, self.model = db, client, model
        self.lock = Lock()

    def execute(self, session_id, question, trace=False, *, on_step=None):
        """Chuyển yêu cầu HTTP thành một lượt Agent. None dùng để đọc lịch sử."""
        with self.lock:
            try:
                agent = make_agent(self.client, self.db, EMAIL, "api:" + session_id, self.model)
                if question is None:
                    return [HistoryItem(**{**row, "answer": http_answer(row["answer"])})
                            for row in agent.history()]
                self.client.calls.clear()
                result = agent.turn(question, trace, on_step=on_step)
            except (FileNotFoundError, ImportError, sqlite3.Error, RuntimeError, ValueError) as exc:
                raise HTTPException(503, "Không chạy được Agent. Kiểm tra SQLite, MCP và Qwen.") from exc
            route = result["route"]
            if route == "not_found":
                raise HTTPException(404, result["answer"])
            if route in ("blocked", "quote_changed", "order_not_delivered", "item_quantity_unavailable",
                         "invalid_replacement", "payment_not_found", "insufficient_gift_balance"):
                raise HTTPException(409, {"route": route, "message": http_answer(result["answer"])})
            if trace:
                result.setdefault("trace", {})["mcp_calls"] = self.client.calls.copy()
            result["answer"] = http_answer(result["answer"])
            return Answer(session_id=session_id, **result)


def get_service(request: Request) -> AgentService:
    """FastAPI gọi hàm này khi gặp Depends để lấy service của ứng dụng."""
    return request.app.state.service


Service = Annotated[AgentService, Depends(get_service)]


def create_app(db=None, model=None):
    """Cho phép test dùng file tạm và Qwen giả lập, tách hẳn DB demo buổi học."""
    path = Path(db or os.getenv("TRUSTRAG_RETAIL_DB") or retail.ROOT / "store/buoi17.sqlite3")
    # Nhật ký quan sát dùng file SQLite riêng, không trộn với dữ liệu đơn hàng.
    observe_path = Path(os.getenv("TRUSTRAG_OBSERVABILITY_DB") or path.with_name(path.stem + ".observability.sqlite3"))
    observability = Observability(observe_path)

    @asynccontextmanager
    async def lifespan(app):
        # Khởi tạo một lần. Qwen chỉ nạp trọng số khi có câu hỏi cần suy luận.
        retail.init_demo(path)
        with open_client(path, EMAIL) as client:
            client.observability_path = observe_path
            app.state.service = AgentService(path, client, model or LocalLLM())
            yield  # Trong thời gian này FastAPI nhận request. Khi tắt, with đóng MCP.

    api = FastAPI(title="TrustRAG Retail", version="1.0", lifespan=lifespan,
                  description="Buổi 17. Demo local cho An, dùng SQLite và Qwen. Không thanh toán thật.")
    api.state.observability = observability
    api.add_middleware(TraceMiddleware, store=observability)

    ui = Path(__file__).with_name("chat_ui")
    api.mount("/ui", StaticFiles(directory=ui), name="ui")

    @api.get("/", include_in_schema=False)
    def home():
        """Mở giao diện cùng nguồn với API, không cần chạy thêm server frontend."""
        return FileResponse(ui / "index.html")

    @api.post("/api/chat/stream", response_class=StreamingResponse,
              responses={200: {"content": {"text/event-stream": {}}}})
    async def chat_stream(body: ChatInput, service: Service):
        """SSE qua POST. Gửi các bước xử lý rồi kết thúc bằng result hoặc error."""
        return StreamingResponse(stream_chat(service, body), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @api.get("/health")
    async def health(service: Service):
        """Kiểm tra ứng dụng và danh mục MCP. Không kích hoạt suy luận."""
        return {"status": "ok", "tools": sorted(service.client.tools)}

    @api.get("/observability/summary")
    async def observability_summary():
        """Xem số request, lỗi, thời gian phản hồi trung bình và tổng số lần gọi tool."""
        return observability.summary()

    @api.get("/observability/traces/{trace_id}")
    async def observability_trace(trace_id: str):
        """Xem timeline của request bằng trace_id trong header X-Trace-Id."""
        if len(trace_id) != 32 or any(ch not in "0123456789abcdef" for ch in trace_id):
            raise HTTPException(422, "trace_id phải gồm 32 ký tự hex.")
        events = observability.trace(trace_id)
        if not events:
            raise HTTPException(404, "Không tìm thấy trace_id.")
        return {"trace_id": trace_id, "events": events}

    @api.post("/api/chat", response_model_exclude_none=True)
    def chat(body: ChatInput, service: Service) -> Answer:
        """Đặt câu hỏi hoặc tạo bản xem trước. trace=true để quan sát MCP."""
        return service.execute(body.session_id, body.question, body.trace)

    @api.get("/api/sessions/{session_id}/history")
    def history(session_id: SessionId, service: Service) -> list[HistoryItem]:
        """Xem tối đa 20 lượt trong phiên theo thứ tự thời gian."""
        return service.execute(session_id, None)

    @api.get("/api/sessions/{session_id}/status", response_model_exclude_none=True)
    def status(session_id: SessionId, service: Service) -> Answer:
        """Đọc checkpoint đang chờ xác nhận."""
        return service.execute(session_id, "/status")

    @api.post("/api/returns/confirm", response_model_exclude_none=True)
    def confirm(body: ConfirmInput, service: Service) -> Answer:
        """Xác nhận đúng bản xem trước của phiên cho cả đổi và trả hàng."""
        return service.execute(body.session_id, "/confirm " + body.request_id)

    @api.post("/api/sessions/{session_id}/reset", response_model_exclude_none=True)
    def reset(session_id: SessionId, service: Service) -> Answer:
        """Bỏ ngữ cảnh đang chọn, không xóa lịch sử hoặc hoàn tác đơn đã xác nhận."""
        return service.execute(session_id, "/reset")

    return api


app = create_app()
