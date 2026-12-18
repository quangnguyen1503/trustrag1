"""Buổi 16. MCP server cục bộ chỉ đọc, giao tiếp với Host bằng stdin/stdout."""
import argparse
from contextlib import closing
from functools import wraps
from pathlib import Path
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from . import retail
from .retail_cli import _ask_policy, build_policy_rag

OrderId = Annotated[str, Field(pattern=r"^#[0-9]{1,20}$")]
Sku = Annotated[str, Field(pattern=r"^[A-Z0-9-]{1,40}$")]
Quantity = Annotated[int, Field(ge=1, le=99, strict=True)]


def business_errors(fn):
    """Giữ mã lỗi nghiệp vụ để Agent có thể xử lý giống khi gọi Python trực tiếp."""
    @wraps(fn)
    def wrapped(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except retail.RetailError as exc:
            return {"error": exc.code, "message": str(exc), "rule": exc.rule}
    return wrapped


def build_server(db, email):
    """Đường dẫn và khách hàng thuộc cấu hình tiến trình, không nằm trong tham số tool."""
    server = FastMCP("TrustRAG Retail", log_level="WARNING")
    # Khởi tạo TF-IDF một lần trước khi server bắt đầu đọc stdin trên Windows.
    policy_rag = build_policy_rag("tfidf")

    @server.tool()
    @business_errors
    def get_order(order_id: OrderId) -> dict[str, Any]:
        """Tra trạng thái, mã món và số lượng của đơn thuộc khách hàng hiện tại."""
        with closing(retail._connect(db, read_only=True)) as conn, conn:
            conn.execute("BEGIN")
            order = retail._order(conn, retail._customer(conn, email), order_id)
            items = retail._order_items(conn, order_id)
            return {"id": order["id"], "status": order["status"],
                    "items": [{k: row[k] for k in ("item_id", "label", "quantity")} for row in items.values()]}

    @server.tool()
    def search_policy(query: Annotated[str, Field(min_length=1, max_length=500)]) -> dict[str, Any]:
        """Tìm một đoạn chính sách đổi trả và nguồn bằng TF-IDF."""
        result = _ask_policy(query, "tfidf", rag=policy_rag)
        return {"answer": result["answer"], "sources": result["sources"]}

    def quote(order_id, selection, quantity, kind):
        """Tái dùng quy tắc Retail trong một giao dịch chỉ đọc. Không tạo bản nháp."""
        with closing(retail._connect(db, read_only=True)) as conn, conn:
            conn.execute("BEGIN")
            customer = retail._customer(conn, email)
            payment = retail._order(conn, customer, order_id)["original_payment_id"]
            result = retail._quote(conn, customer, order_id, kind, [selection] * quantity, payment)
            return {k: result[k] for k in ("order_id", "action", "currency", "refund_cents", "charge_cents")}

    @server.tool()
    @business_errors
    def quote_return(order_id: OrderId, item_id: Sku, quantity: Quantity) -> dict[str, Any]:
        """Tính tiền hoàn dự kiến cho một mã hàng theo giá lúc mua."""
        return quote(order_id, item_id, quantity, "return")

    @server.tool()
    @business_errors
    def quote_exchange(order_id: OrderId, item_id: Sku, replacement: Sku, quantity: Quantity) -> dict[str, Any]:
        """Tính chênh lệch khi đổi một mã hàng sang biến thể khác."""
        return quote(order_id, item_id + "=" + replacement, quantity, "exchange")

    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    # stdout dành riêng cho thông điệp MCP. Không print log tại đây.
    build_server(args.db, args.email).run(transport="stdio")
