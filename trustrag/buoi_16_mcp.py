"""Buổi 16. Host mẫu dùng MCP Client để khám phá tool, gọi trực tiếp hoặc chạy Qwen."""
import argparse
import json
import sys
from pathlib import Path

from trustrag.mcp_agent import make_agent
from trustrag.mcp_client import open_client


def show(data):
    """In JSON tiếng Việt trên terminal của Host."""
    print(json.dumps(data, ensure_ascii=False, indent=2))


def run(client, args):
    """Hai lệnh đầu không nạp model, rất tiện khi kiểm tra giao thức."""
    if args.cmd == "list":
        show([{"name": name, "description": tool.description, "inputSchema": tool.inputSchema}
              for name, tool in client.tools.items()])
    elif args.cmd == "call":
        params = {k: v for k, v in vars(args).items() if k in
                  ("order_id", "query", "item_id", "replacement", "quantity") and v is not None}
        show(client.call(args.name, **params))
    else:
        from trustrag.local_llm import LocalLLM
        agent = make_agent(client, args.db, args.email, args.session, LocalLLM())
        while True:
            try:
                question = args.question if args.question is not None else input("Bạn (/exit)> ")
            except EOFError:
                break
            if question.strip() == "/exit":
                break
            client.calls.clear()
            if question.strip() == "/history":
                show(agent.history())
            else:
                out = agent.turn(question, args.trace)
                if args.trace:
                    out.setdefault("trace", {})["mcp_calls"] = client.calls.copy()
                show(out)
            if args.question is not None:
                break


def main():
    """DB và email do Host cung cấp khi mở phiên. Qwen chỉ chọn tên hành động."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--email", required=True)
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("list")
    call = commands.add_parser("call")
    call.add_argument("name")
    for field in ("order-id", "query", "item-id", "replacement"):
        call.add_argument("--" + field)
    call.add_argument("--quantity", type=int)
    agent = commands.add_parser("agent")
    agent.add_argument("--session", required=True)
    agent.add_argument("--trace", action="store_true")
    agent.add_argument("question", nargs="?")
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("Cần chạy retail init trước.")
    with open_client(args.db, args.email) as client:
        try:
            run(client, args)
        except (ValueError, FileNotFoundError, ImportError, RuntimeError) as exc:
            print(json.dumps({"error": getattr(exc, "code", "mcp_error"), "message": str(exc)},
                             ensure_ascii=False), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
