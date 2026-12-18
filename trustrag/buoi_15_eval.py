"""Buổi 15. Chạy từng kịch bản trên SQLite tạm, giữ kết quả thật để chấm lại."""
import argparse
import json
import sqlite3
from contextlib import closing, ExitStack
from functools import wraps
from inspect import signature
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from trustrag import retail
from trustrag.local_llm import LocalLLM, MODEL_FILE
from trustrag.react_agent import ReactAgent
from trustrag.retail_agent import RetailAgent
from trustrag.retail_cli import _ask_policy

ROOT = Path(__file__).resolve().parent
CASES = json.loads((ROOT / "data/eval/agent15.json").read_text(encoding="utf-8"))
MODES = ("workflow", "react", "langgraph")
EMAIL = "an@example.test"


def snapshot(db):
    """Đọc độc lập trạng thái tất cả đơn và yêu cầu, kể cả khi Agent nói đã thành công."""
    with closing(sqlite3.connect(db)) as conn:
        orders = dict(conn.execute("SELECT id, status FROM orders"))
        requests = [dict(id=key, customer=customer, order=order, confirmed=bool(stamp),
                         quote=json.loads(details)["quote"])
                    for key, customer, order, stamp, details in conn.execute(
                        "SELECT id,customer_id,order_id,confirmed_at,details FROM retail_requests ORDER BY rowid")]
    return {"orders": orders, "requests": requests}


def watch(fn, name, log):
    """Ghi tên và đối số thực tế trước khi gọi hàm gốc, kể cả khi hàm từ chối."""
    @wraps(fn)
    def recorded(*args, **kwargs):
        values = signature(fn).bind(*args, **kwargs).arguments
        log.append({"tool": name, "args": {k: v for k, v in values.items()
                                          if k not in ("db", "connection")}})
        return fn(*args, **kwargs)
    return recorded


def run_case(mode, case, model, search):
    """Tách DB theo ca. Các lượt trong cùng ca dùng lại phiên để đo Memory và xác nhận."""
    classes = {"workflow": RetailAgent, "react": ReactAgent}
    if mode == "langgraph":
        from trustrag.graph_agent import GraphAgent
        classes[mode] = GraphAgent
    with TemporaryDirectory(prefix="trustrag15-") as folder, ExitStack() as stack:
        db = Path(folder) / "demo.sqlite3"
        retail.init_demo(db)
        row = {"mode": mode, "id": case["id"], "before": snapshot(db), "turns": {}}
        log = []
        # Chạy tuần tự, gỡ các hàm theo dõi sau mỗi kịch bản.
        for attr, name in (("order_details", "order"), ("estimate", "estimate"),
                           ("preview", "preview"), ("confirm", "confirm")):
            stack.enter_context(patch.object(retail, attr, watch(getattr(retail, attr), name, log)))
        stack.enter_context(patch.object(model, "structured", wraps=model.structured))
        agent = classes[mode](db, EMAIL, case["id"], model, watch(search, "policy", log))

        def ask(label, question):
            """Đo từ lúc nhận câu hỏi đến lúc có kết quả, tách chi phí chụp DB."""
            log.clear()
            model.structured.reset_mock()
            start = perf_counter()
            out = agent.turn(question, trace=True)
            elapsed = round((perf_counter() - start) * 1000, 2)
            row["turns"][label] = {"question": question, "result": out, "tools": log.copy(),
                                   "llm_calls": model.structured.call_count, "ms": elapsed, "db": snapshot(db)}
            return out

        if case.get("setup"):
            ask("setup", case["setup"])
        result = ask("main", case["question"])
        if case.get("confirm"):
            ask("wrong", "/confirm sai")
            key = result.get("preview", {}).get("request_id")
            if key:
                ask("approve", "/confirm " + key)
                ask("repeat", "/confirm " + key)
        return row


def main():
    """Chạy Qwen một lần nạp cho cả bộ. Có thể giới hạn theo mã ca hoặc chế độ."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, help="đọc và chấm lại JSON, không nạp model")
    parser.add_argument("--show", choices=[c["id"] for c in CASES], help="xem từng bước của một ca")
    parser.add_argument("--modes", nargs="+", choices=MODES, default=MODES)
    parser.add_argument("--ids", nargs="+", choices=[c["id"] for c in CASES])
    parser.add_argument("--output", type=Path, help="lưu JSON gồm cả điểm chi tiết và bảng tổng hợp")
    parser.add_argument("--rescore", action="store_true", help="dùng tiêu chí mới khi đọc báo cáo cũ")
    args = parser.parse_args()
    if args.report:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        if args.rescore:
            current = {c["id"]: c for c in CASES}
            for old in report["cases"]:
                if any(old.get(k) != current.get(old["id"], {}).get(k)
                       for k in ("id", "setup", "question", "confirm")):
                    parser.error("Kịch bản đã thay đổi. Cần chạy lại Agent.")
            report["cases"] = [current[c["id"]] for c in report["cases"]]
        if args.ids or args.modes != MODES:
            report["rows"] = [row for row in report["rows"] if row["mode"] in args.modes
                              and (not args.ids or row["id"] in args.ids)]
        if not report["rows"]:
            parser.error("Chưa có kết quả phù hợp.")
        review(report, args.show)
        if args.output:
            if args.output.resolve() == args.report.resolve():
                parser.error("Chọn tên khác để giữ báo cáo gốc.")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    if args.rescore:
        parser.error("--rescore cần --report")
    args.output = args.output or ROOT / "store/buoi15.json"
    cases = [c for c in CASES if not args.ids or c["id"] in args.ids]
    model = LocalLLM()
    model._load()
    report = {"model": MODEL_FILE, "backend": "tfidf", "cases": cases, "rows": [], "modes": args.modes}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for index, case in enumerate(cases):
        # Luân phiên thứ tự chạy để một chế độ không luôn phải chạy đầu tiên.
        offset = index % len(args.modes)
        for mode in args.modes[offset:] + args.modes[:offset]:
            row = run_case(mode, case, model, lambda query: _ask_policy(query, "tfidf"))
            report["rows"].append(row)
            turn = row["turns"]["main"]
            print(mode, case["id"], turn["result"]["route"], turn["llm_calls"], turn["ms"], flush=True)
            args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    review(report, args.show)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def review(report, show=None):
    """In bảng tổng hợp rồi so sánh câu trả lời, công cụ và trạng thái từng lượt."""
    from trustrag.agent_metrics import display
    display(report)
    for row in report["rows"]:
        if row["id"] != show:
            continue
        print("\n", row["mode"], row["metrics"])
        for label, turn in row["turns"].items():
            out = turn["result"]
            print(label, turn["question"], "→", out["route"], out["answer"])
            print("  Tool", [c["tool"] for c in turn["tools"]], "DB", turn["db"]["orders"])
            if out.get("sources"):
                print("  Nguồn", [s.get("path") for s in out["sources"]])


if __name__ == "__main__":
    main()
