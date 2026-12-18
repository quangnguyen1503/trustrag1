"""Thử HTTP thật qua Uvicorn, Qwen và MCP trên database mẫu tự dọn sau khi chạy."""
import socket
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import httpx
import uvicorn

from trustrag.agent_api import create_app


def exercise(client):
    """Đóng vai ứng dụng gọi API. Không dùng database đang học của bạn."""
    session = "test17"
    url = f"/api/sessions/{session}"
    print("Health", client.get("/health").raise_for_status().json(), flush=True)
    assert client.get("/docs").status_code == 200
    assert "/api/chat" in client.get("/openapi.json").json()["paths"]
    for question in ["Xem đơn #1042", "Tôi muốn trả lại một chiếc áo trong đơn này. Được hoàn bao nhiêu tiền? Tra cả chính sách giúp tôi."]:
        response = client.post("/api/chat", json={"session_id": session, "question": question, "trace": True})
        print(response.status_code, response.text[:230], flush=True)
        result = response.raise_for_status().json()
        print("MCP", result["trace"]["mcp_calls"], flush=True)
    assert result["route"] == "awaiting_confirmation"
    draft = client.get(url + "/status").raise_for_status().json()["preview"]
    assert draft["order_id"] == "#1042" and draft["refund_cents"] == 2500
    # Chỉ tự động xác nhận trên database tạm do test này vừa khởi tạo.
    consent = {"session_id": session, "request_id": draft["request_id"], "approved": True}
    endpoint = "/api/returns/confirm"
    assert client.post(endpoint, json={**consent, "approved": False}).status_code == 422
    assert client.post(endpoint, json={**consent, "session_id": "khac"}).status_code == 409
    receipt = client.post(endpoint, json=consent).raise_for_status().json()["receipt"]
    assert receipt["order_status"] == "return requested"
    assert client.post(endpoint, json=consent).status_code == 409
    assert client.get(url + "/status").json()["route"] == "idle"
    print("Lịch sử", [r["route"] for r in client.get(url + "/history").json()])


def main():
    """Chọn cổng còn trống, chỉ lắng nghe trên máy này và tắt server khi xong."""
    with TemporaryDirectory() as folder, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        app = create_app(Path(folder) / "test.sqlite3")
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", ws="none"))
        worker = Thread(target=server.run, kwargs={"sockets": [sock]})
        worker.start()
        try:
            deadline = time.monotonic() + 60
            while not server.started:
                if not worker.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("Uvicorn chưa khởi động được.")
                time.sleep(0.1)
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=180, trust_env=False) as client:
                exercise(client)
            print("HTTP OK")
        finally:
            server.should_exit = True
            worker.join()


if __name__ == "__main__":
    main()
