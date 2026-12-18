"""Client học SSE. Chạy trong terminal thứ hai sau khi khởi động Uvicorn."""
import argparse
import json
from time import perf_counter

import httpx


def main():
    """In thời điểm client nhận từng sự kiện thay vì chờ đủ câu trả lời."""
    parser = argparse.ArgumentParser()
    parser.add_argument("question", nargs="?", default="Xem đơn #1042")
    parser.add_argument("--port", type=int, default=8017)
    parser.add_argument("--session", default="terminal18")
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.port}/api/chat/stream"
    body = {"session_id": args.session, "question": args.question}
    start = perf_counter()
    name = ""
    with httpx.stream("POST", url, json=body, timeout=180, trust_env=False) as response:
        if response.is_error:
            print(response.status_code, response.read().decode("utf-8"))
            return 1
        # Mỗi sự kiện của TrustRAG gồm một dòng event và một dòng data dạng JSON.
        for line in response.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                print(f"{perf_counter() - start:6.2f}s  {name:6}", data, flush=True)
                if name == "result":
                    return 0
                if name == "error":
                    return 1
    print("Kết nối đã đóng khi chưa nhận kết quả.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
