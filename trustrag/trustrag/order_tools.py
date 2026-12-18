"""Buổi 11. Qwen đề xuất thao tác, Python quyết định có được gọi hàm hay không."""

import re

from . import retail


def object_schema(**fields):
    """Mỗi tên tham số trở thành một trường bắt buộc trong JSON."""
    return {"type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False}


CALL = object_schema(
    name={"type": "string", "enum": ["get_order", "unsupported"]},
    arguments=object_schema(order_id={"type": "string"}),
)
VIEWS = ["status", "items", "summary", "unsupported"]
VIEW = object_schema(view={"type": "string", "enum": VIEWS})
PLAN = (
    'Chọn công cụ cho câu hỏi. Trả JSON {"name":"get_order","arguments":{"order_id":"#..."}} '
    'để xem trạng thái giao hàng hoặc danh sách món. Sao chép nguyên mã đơn gồm cả dấu #. '
    'Nếu yêu cầu thay đổi, hủy, hoàn tiền, giá, ngày giao hoặc ngoài phạm vi, chọn name="unsupported".'
)
SELECT = (
    'Đọc câu hỏi và kết quả get_order. Trả JSON có trường view. Chọn status nếu hỏi trạng thái, '
    'items nếu hỏi các món, summary nếu hỏi cả hai hoặc xem chung, unsupported nếu thiếu thông tin.'
)
STATUS = {"pending": "đang chờ xử lý", "processed": "đã xử lý", "delivered": "đã giao",
          "cancelled": "đã hủy", "return requested": "đã yêu cầu trả hàng",
          "exchange requested": "đã yêu cầu đổi hàng"}
LIMIT = "Mình chỉ có thể tra trạng thái và các món trong một đơn hàng."


def render(order, view):
    """Python điền dữ kiện từ SQLite vào mẫu Qwen chọn để giữ đúng số lượng."""
    parts = [f"Đơn {order['order_id']}"]
    if view in ("status", "summary"):
        parts.append(STATUS[order["status"]])
    if view in ("items", "summary"):
        items = [f"{item['quantity']} × {item['label']}" for item in order["items"]]
        prefix = ". Đơn gồm " if view == "summary" else " gồm "
        return " ".join(parts) + prefix + ", ".join(items) + "."
    return " ".join(parts) + "."


def ask_order(llm, db, email, question, *, trace=False):
    """Đi từ câu hỏi đến một lần đọc SQLite tối đa. Trace giúp quan sát từng bước."""
    steps = {}

    def finish(route, answer):
        # Khi không bật --trace, chỉ in kết quả cuối cùng và tên nhánh xử lý.
        result = {"route": route, "answer": answer}
        if trace:
            result["trace"] = steps
        return result

    # 1. Chặn đầu vào mơ hồ trước khi nạp model. Mã demo có dạng #1042.
    if len(question) > 500:
        return finish("clarify", "Bạn hãy rút gọn câu hỏi còn tối đa 500 ký tự.")
    ids = re.findall(r"(?<!\w)#[0-9]+\b", question)
    if len(ids) != 1 or question.count("#") != 1:
        return finish("clarify", "Bạn hãy nhập đúng một mã đơn, ví dụ #1042.")

    # 2. Qwen đề xuất lời gọi. So sánh toàn bộ dict để chặn cả tham số thừa như email.
    call = llm.structured(PLAN, {"question": question}, CALL)
    steps["proposal"] = call
    if isinstance(call, dict) and call.get("name") == "unsupported":
        return finish("unsupported", LIMIT)
    if call != {"name": "get_order", "arguments": {"order_id": ids[0]}}:
        return finish("blocked", "Đề xuất gọi hàm không hợp lệ. Bạn hãy hỏi lại.")

    # 3. Chỉ có một hàm được phép chạy. Email và db do ứng dụng cung cấp.
    try:
        order = retail.get_order(db, email, call["arguments"]["order_id"])
    except retail.RetailError as exc:
        if exc.code not in ("order_not_found", "customer_not_found"):
            raise
        return finish("not_found", "Không tìm thấy đơn trong tài khoản này.")

    # 4. Đưa kết quả vào lượt suy luận thứ hai. Không cấp thêm quyền gọi hàm.
    steps["tool_result"] = order
    choice = llm.structured(SELECT, {"question": question, "get_order": order}, VIEW)
    steps["selection"] = choice
    if choice == {"view": "unsupported"}:
        return finish("unsupported", LIMIT)
    if not isinstance(choice, dict) or choice.get("view") not in VIEWS or len(choice) != 1:
        return finish("blocked", "Không chọn được mẫu trả lời hợp lệ.")
    return finish("get_order", render(order, choice["view"]))
