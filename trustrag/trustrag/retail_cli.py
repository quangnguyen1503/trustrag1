"""Các lệnh tra chính sách, tra đơn và xác nhận yêu cầu đổi trả."""

import json
import sqlite3
import sys
from pathlib import Path

from . import retail
from .embedding import Embedder
from .index import Index
from .rag import RAG


def add_retail_commands(parser) -> None:
    # Thêm các lệnh con và quy định tham số nào bắt buộc, chẳng hạn email cho lệnh tra đơn.
    # --db thuộc nhóm retail, nên đứng trước lệnh con: retail --db <tệp> preview ...
    parser.add_argument("--db", type=Path, default=retail.DEFAULT_DB, help="đường dẫn cơ sở dữ liệu SQLite")
    commands = parser.add_subparsers(dest="retail_cmd", required=True)
    commands.add_parser("init", help="tạo cơ sở dữ liệu và nạp đơn hàng mẫu")
    policy = commands.add_parser("policy", help="hỏi chính sách đổi trả bằng tiếng Việt")
    policy.add_argument("question")

    order = commands.add_parser("order", help="xem đơn và các biến thể có thể đổi")
    draft = commands.add_parser("preview", help="xem trước món, phương thức và số tiền")
    confirm = commands.add_parser("confirm", help="xác nhận bản xem trước")
    for command in (order, draft, confirm):
        command.add_argument("--email", required=True, help="email khách hàng trong dữ liệu mẫu")
    for command in (order, draft):
        command.add_argument("order_id")
    draft.add_argument("--action", choices=["return", "exchange"], required=True)
    # argparse gom các lần nhập --item thành danh sách. Tầng nghiệp vụ sẽ kiểm tra số lượng.
    draft.add_argument("--item", action="append", required=True, help="MÓN hoặc MÓN=MÓN_MỚI; lặp lại để tăng số lượng")
    draft.add_argument("--payment", required=True, help="mã phương thức thanh toán")
    confirm.add_argument("request_id")
    confirm.add_argument("--yes", action="store_true", help="đồng ý thực hiện đúng yêu cầu đã xem trước")


def _ask_policy(question: str, backend: str) -> dict:
    # Lập chỉ mục từ chính sách đổi trả. RAG trích đoạn phù hợp nhất nếu đạt ngưỡng điểm.
    embedder = Embedder(backend=backend)
    index = Index.build(retail.RETAIL_DATA / "policy", embedder, max_chars=500, overlap_sents=0)
    result = RAG(index, embedder, k=1, min_score=0.15, use_llm=False).ask(question, include_context=True)
    # Dùng context để tra tên tệp rồi bỏ nội dung thô khỏi JSON trả cho terminal.
    context = result.pop("context")
    if result["sources"]:
        # Dùng tên tệp của đoạn tìm được để người đọc mở đúng điều khoản.
        result["sources"][0]["path"] = retail.policy_source(context[0]["doc"])
    return result


def run_retail(args) -> int:
    # CLI chuyển tham số cho hàm nghiệp vụ. Mỗi hàm chịu trách nhiệm đọc hoặc ghi SQLite.
    try:
        if args.retail_cmd == "init":
            retail.init_demo(args.db)
            result = {"status": "ready", "database": str(args.db.resolve())}
        elif args.retail_cmd == "policy":
            result = _ask_policy(args.question, args.backend)
        elif args.retail_cmd == "order":
            result = retail.order_details(args.db, args.email, args.order_id)
        elif args.retail_cmd == "preview":
            result = retail.preview(args.db, args.email, args.order_id, args.action, args.item, args.payment)
        elif args.retail_cmd == "confirm":
            result = retail.confirm(args.db, args.email, args.request_id, yes=args.yes)
    except retail.RetailError as exc:
        # Gửi lỗi qua stderr để stdout có thể được đọc trực tiếp bằng ConvertFrom-Json.
        error = {"error": exc.code, "message": str(exc)}
        if exc.rule is not None:
            error["source"] = retail.policy_source(exc.rule)
        print(json.dumps(error, ensure_ascii=False), file=sys.stderr)
        return 1
    except sqlite3.Error as exc:
        print(json.dumps({"error": "database_error", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1

    # Chuyển dict sang JSON giữ dấu tiếng Việt. Mã thoát 0 cho hệ điều hành biết lệnh đã thành công.
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
