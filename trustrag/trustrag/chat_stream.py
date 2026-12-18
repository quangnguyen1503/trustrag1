"""Buổi 18. Đưa tiến độ thực từ luồng chạy LangGraph về HTTP theo định dạng SSE."""
import asyncio
import json
import logging

from fastapi import HTTPException


def event(name, data):
    """Hai ký tự xuống dòng kết thúc một sự kiện. JSON giữ nguyên tiếng Việt."""
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def stream_chat(service, body):
    """Mỗi request có một hàng đợi. Model chạy ở luồng khác để API vẫn gửi được tiến độ."""
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue()

    def send_step(step):
        # Callback chạy ở luồng của Agent. Chuyển dữ liệu về đúng event loop của FastAPI.
        loop.call_soon_threadsafe(queue.put_nowait, ("step", step))

    async def produce():
        try:
            answer = await asyncio.to_thread(service.execute, body.session_id, body.question,
                                             body.trace, on_step=send_step)
            queue.put_nowait(("result", answer.model_dump(exclude_none=True)))
        except HTTPException as exc:
            # Header 200 đã gửi. Lỗi nghiệp vụ từ đây đi trong sự kiện error.
            detail = exc.detail
            message = detail.get("message") if isinstance(detail, dict) else detail
            queue.put_nowait(("error", {"status": exc.status_code, "message": message}))
        except Exception:
            logging.exception("Lỗi khi chạy Agent qua SSE")
            queue.put_nowait(("error", {"status": 500, "message": "Không hoàn tất được lượt hỏi."}))

    task = asyncio.create_task(produce())
    try:
        yield event("start", {"session_id": body.session_id})
        while True:
            try:
                name, data = await asyncio.wait_for(queue.get(), timeout=10)
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"
                continue
            yield event(name, data)
            if name in ("result", "error"):
                break
    finally:
        # Ngắt HTTP không thể dừng an toàn một phép suy luận CPU đang chạy.
        # Lượt đã bắt đầu có thể vẫn lưu nháp. Xác nhận luôn cần endpoint riêng.
        if not task.done():
            task.cancel()
