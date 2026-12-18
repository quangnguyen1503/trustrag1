"""Dùng chung Agent MCP cho CLI buổi 16 và FastAPI buổi 17."""
from contextlib import closing

from . import retail


def make_agent(client, db, email, session, model):
    """Chỉ chế độ agent cần LangGraph. Dùng lại các node đã học ở buổi 14."""
    from trustrag.graph_agent import GraphAgent

    class McpAgent(GraphAgent):
        def lookup(self, order_id):
            """Cùng dạng dữ liệu với buổi 13, không trả thông tin thẻ qua MCP."""
            order = client.call("get_order", order_id=order_id)
            return {**order, "original_payment_id": None}

        def price(self, order, kind, items):
            """Chuyển TEE-S=TEE-M thành hai trường trong schema của MCP."""
            old, _, new = items[0].partition("=")
            args = {"order_id": order["id"], "item_id": old, "quantity": len(items)}
            if kind == "exchange":
                args["replacement"] = new
            quote = client.call("quote_" + kind, **args)
            # Phương thức thanh toán chỉ dùng ở Host khi chuẩn bị nháp.
            with closing(retail._connect(self.db, read_only=True)) as conn:
                customer = retail._customer(conn, self.email)
                payment = retail._order(conn, customer, order["id"])["original_payment_id"]
            return quote, payment

    def search(query):
        """Chuyển truy vấn chuẩn hóa ở buổi 13 cho công cụ RAG."""
        return client.call("search_policy", query=query)

    if set(client.tools) != {"get_order", "search_policy", "quote_return", "quote_exchange"}:
        raise ValueError("Thiếu công cụ Retail. Kiểm tra bằng lệnh list.")
    return McpAgent(db, email, "mcp:" + session, model, search)
