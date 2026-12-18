"""Luồng đổi trả thực hành dựa trên chính sách retail của τ-bench."""

import json
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
RETAIL_DATA = ROOT / "data" / "retail"
DEFAULT_DB = ROOT / "store" / "retail.sqlite3"
REQUESTED_STATUS = {"return": "return requested", "exchange": "exchange requested"}


def policy_source(rule: str) -> str:
    # Nhận mã điều khoản như hoan_tien và trả đường dẫn Markdown để người dùng tra lại.
    return f"data/retail/policy/{rule}.md"


class RetailError(ValueError):
    def __init__(self, code: str, message: str, rule: str | None = None):
        # Giữ thông báo dễ đọc trong ValueError và thêm mã lỗi cùng mã điều khoản cho CLI.
        super().__init__(message)
        self.code = code
        self.rule = rule


def _connect(db: Path, *, create: bool = False, read_only: bool = False) -> sqlite3.Connection:
    # Nhận đường dẫn tệp và trả kết nối SQLite. Row cho phép đọc theo tên cột, ví dụ row["status"].
    if not create and not db.is_file():
        raise RetailError("database_missing", "Chạy `retail init` để tạo dữ liệu mẫu trước.")
    # Chỉ `init` được tạo tệp. Các lệnh khác báo lỗi khi đường dẫn chưa có cơ sở dữ liệu.
    mode = "rwc" if create else "rw"
    if read_only:
        mode = "ro"  # SQLite tự chặn lệnh ghi của công cụ tra cứu.
    conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode={mode}", uri=True)
    conn.row_factory = sqlite3.Row
    # SQLite cần bật kiểm tra khóa ngoại trên từng kết nối.
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_demo(db: Path) -> None:
    # Chuẩn bị tệp cơ sở dữ liệu bằng cấu trúc bảng và tập đơn hàng mẫu.
    schema = (RETAIL_DATA / "schema.sql").read_text(encoding="utf-8")
    seed = (RETAIL_DATA / "demo.sql").read_text(encoding="utf-8")
    db.parent.mkdir(parents=True, exist_ok=True)
    # Tạo bảng và nạp đơn mẫu trong cùng một giao dịch để tránh khởi tạo dở dang.
    with closing(_connect(db, create=True)) as conn, conn:
        conn.executescript(f"BEGIN IMMEDIATE;\n{schema}\n{seed}\nCOMMIT;")


def _customer(conn: sqlite3.Connection, email: str) -> str:
    # Email là khóa tra khách trong dữ liệu mẫu. Các truy vấn sau dùng ID khách để giới hạn phạm vi.
    # Dấu ? là chỗ SQLite gắn giá trị. Dấu phẩy trong (email.strip(),) tạo tuple một phần tử.
    row = conn.execute("SELECT id FROM customers WHERE email = ?", (email.strip(),)).fetchone()
    if row is None:
        raise RetailError("customer_not_found", "Không xác định được khách hàng từ email mẫu.", "so_huu")
    return row["id"]


def _order(conn: sqlite3.Connection, customer: str, order_id: str) -> sqlite3.Row:
    # Lọc quyền sở hữu ngay trong truy vấn. Đơn của khách khác cũng cho kết quả không tìm thấy.
    row = conn.execute(
        "SELECT id, status, original_payment_id FROM orders WHERE id = ? AND customer_id = ?",
        (order_id, customer),
    ).fetchone()
    if row is None:
        raise RetailError("order_not_found", "Không tìm thấy đơn trong tài khoản này.", "so_huu")
    return row


def _order_items(conn: sqlite3.Connection, order_id: str) -> dict:
    # Giá khách đã trả nằm ở dòng đơn hàng. Danh mục chỉ bổ sung tên và nhóm sản phẩm tại đây.
    rows = conn.execute(
        """SELECT oi.item_id, oi.quantity, oi.paid_unit_cents, v.product_id, v.label
           FROM order_items AS oi JOIN variants AS v ON v.id = oi.item_id
           WHERE oi.order_id = ? ORDER BY oi.item_id""",
        (order_id,),
    )
    # Dùng mã mặt hàng làm khóa để khi kiểm tra số lượng có thể tra ngay theo mã.
    return {row["item_id"]: dict(row) for row in rows}


def get_order(db: Path, email: str, order_id: str) -> dict:
    """Buổi 11 chỉ đọc dữ kiện cần cho trợ lý, bỏ thông tin thanh toán."""
    with closing(_connect(db, read_only=True)) as conn, conn:
        conn.execute("BEGIN")
        # Phải kiểm tra chủ đơn trước khi lấy các món theo mã đơn.
        order = _order(conn, _customer(conn, email), order_id)
        items = _order_items(conn, order_id)
        return {"order_id": order["id"], "status": order["status"],
                "items": [{"label": row["label"], "quantity": row["quantity"]}
                          for row in items.values()]}


def order_details(db: Path, email: str, order_id: str) -> dict:
    # Trả thông tin đơn, các biến thể có thể xem và phương thức thanh toán của đúng khách hàng.
    with closing(_connect(db)) as conn, conn:
        # Đọc đơn, các món và phương thức từ cùng một ảnh chụp dữ liệu SQLite.
        conn.execute("BEGIN")
        customer = _customer(conn, email)
        order = _order(conn, customer, order_id)
        items = _order_items(conn, order_id)
        for item in items.values():
            alternatives = conn.execute(
                """SELECT id, label, price_cents, available FROM variants
                   WHERE product_id = ? AND id <> ? ORDER BY id""",
                (item["product_id"], item["item_id"]),
            )
            item["alternatives"] = [dict(row) for row in alternatives]
        payments = conn.execute(
            "SELECT id, kind, balance_cents FROM payment_methods WHERE customer_id = ? ORDER BY id",
            (customer,),
        )
        return {**dict(order), "currency": "USD", "items": list(items.values()),
                "payment_methods": [dict(row) for row in payments]}


def _quote(conn: sqlite3.Connection, customer: str, order_id: str, action: str,
           selections: list[str], payment_id: str) -> dict:
    # `preview` và `confirm` cùng dùng hàm này để áp dụng một bộ quy tắc. Hàm chỉ đọc dữ liệu.
    order = _order(conn, customer, order_id)
    if order["status"] != "delivered":
        raise RetailError("order_not_delivered", f"Đơn có trạng thái '{order['status']}'. Chỉ đơn đã giao mới được đổi trả.",
                          "trang_thai")
    if action not in REQUESTED_STATUS:
        raise RetailError("invalid_action", "Chọn trả hàng (return) hoặc đổi hàng (exchange).")

    # Đếm theo cặp cũ/mới để tính tiền. Đếm thêm theo mã cũ để kiểm tra tổng số lượng đã mua.
    pairs = Counter()
    quantities = Counter()
    for selection in selections:
        # partition() trả ba phần. TEE-S=TEE-M cho mã cũ, dấu = và mã mới. Trả hàng chỉ có mã cũ.
        old, separator, new = selection.partition("=")
        if not old or (action == "return" and separator) or (action == "exchange" and (not new or "=" in new)):
            raise RetailError("invalid_selection", "Dùng mã MÓN cho trả hàng hoặc MÓN=MÓN_MỚI cho đổi hàng.", "mat_hang")
        # Counter tự bắt đầu từ 0 cho khóa mới. Cặp (old, new) đếm số áo được xử lý theo từng cách.
        pairs[old, new] += 1
        quantities[old] += 1
    if not pairs:
        raise RetailError("invalid_selection", "Cần chọn ít nhất một mặt hàng.", "mat_hang")

    bought = _order_items(conn, order_id)
    for item_id, quantity in quantities.items():
        if item_id not in bought or quantity > bought[item_id]["quantity"]:
            raise RetailError("item_quantity_unavailable", f"Đơn không có đủ {quantity} đơn vị của mã {item_id}.", "mat_hang")

    rule = "hoan_tien" if action == "return" else "doi_hang"
    lines = []
    # Chênh lệch tính bằng cent. Số âm là tiền hoàn, số dương là tiền khách trả thêm.
    price_delta = 0
    for (old, new), quantity in sorted(pairs.items()):
        item = bought[old]
        line = {"item_id": old, "label": item["label"], "quantity": quantity,
                "paid_unit_cents": item["paid_unit_cents"]}
        price_delta -= quantity * item["paid_unit_cents"]
        if new:
            # Khi đổi, kiểm tra mã mới cùng sản phẩm và cộng giá danh mục của biến thể mới.
            replacement = conn.execute(
                "SELECT id, label, price_cents, available FROM variants WHERE id = ? AND product_id = ?",
                (new, item["product_id"]),
            ).fetchone()
            if new == old or replacement is None or not replacement["available"]:
                raise RetailError("invalid_replacement", f"{new} phải là biến thể khác, còn khả dụng của cùng sản phẩm với {old}.", rule)
            line["replacement"] = {"item_id": new, "label": replacement["label"],
                                   "unit_price_cents": replacement["price_cents"]}
            price_delta += quantity * replacement["price_cents"]
        lines.append(line)

    # Kiểm tra phương thức thuộc khách. Với trả hàng, chỉ chấp nhận phương thức gốc hoặc thẻ quà tặng.
    payment = conn.execute(
        "SELECT kind, balance_cents FROM payment_methods WHERE id = ? AND customer_id = ?",
        (payment_id, customer),
    ).fetchone()
    if payment is None:
        raise RetailError("payment_not_found", "Phương thức thanh toán không có trong tài khoản này.", "so_huu")
    if action == "return" and payment_id != order["original_payment_id"] and payment["kind"] != "gift_card":
        raise RetailError("invalid_refund_method", "Tiền trả hàng phải về phương thức gốc hoặc thẻ quà tặng của khách.", rule)
    if payment["kind"] == "gift_card" and price_delta > payment["balance_cents"]:
        raise RetailError("insufficient_gift_balance", "Thẻ quà tặng không đủ số dư để trả chênh lệch.", rule)

    return {
        "action": action, "order_id": order_id, "order_status": order["status"],
        "expected_status": REQUESTED_STATUS[action], "items": lines,
        "payment_method": {"id": payment_id, "kind": payment["kind"]}, "currency": "USD",
        "refund_cents": max(-price_delta, 0), "charge_cents": max(price_delta, 0),
        "sources": [policy_source(section) for section in ("so_huu", "trang_thai", "mat_hang", rule, "xac_nhan")],
    }


@contextmanager
def transaction(db, connection=None):
    """Agent có thể gộp thay đổi đơn và lưu hội thoại vào một giao dịch."""
    if connection is not None:
        yield connection
        return
    with closing(_connect(db)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        yield conn


def estimate(db, email, order_id, action, selections, payment_id):
    """Buổi 13 cho Qwen quan sát báo giá trước khi tạo nháp. Không ghi SQLite."""
    with closing(_connect(db, read_only=True)) as conn, conn:
        conn.execute("BEGIN")
        return _quote(conn, _customer(conn, email), order_id, action, selections, payment_id)


def preview(db: Path, email: str, order_id: str, action: str, selections: list[str], payment_id: str,
            *, connection=None) -> dict:
    # Lưu cả lựa chọn đầu vào và kết quả tính để `confirm` có thể tính lại rồi đối chiếu.
    with transaction(db, connection) as conn:
        customer = _customer(conn, email)
        quote = _quote(conn, customer, order_id, action, selections, payment_id)
        request_id = uuid4().hex
        details = json.dumps({"quote": quote, "selections": selections}, ensure_ascii=False)
        conn.execute("INSERT INTO retail_requests (id, customer_id, order_id, details) VALUES (?, ?, ?, ?)",
                     (request_id, customer, order_id, details))
    return {"request_id": request_id, "request_status": "awaiting_confirmation", **quote}


def confirm(db: Path, email: str, request_id: str, *, yes: bool = False, connection=None) -> dict:
    # Nhận mã bản xem trước, kiểm tra lời đồng ý và trả kết quả đã ghi cho đúng khách.
    if yes is not True:
        raise RetailError("confirmation_required", "Kiểm tra bản xem trước rồi xác nhận rõ ràng bằng --yes.", "xac_nhan")

    # Giữ quyền ghi từ lúc đọc đến lúc đổi trạng thái để hai lệnh xác nhận không cùng duyệt một đơn.
    with transaction(db, connection) as conn:
        customer = _customer(conn, email)
        request = conn.execute(
            "SELECT order_id, details, confirmed_at FROM retail_requests WHERE id = ? AND customer_id = ?",
            (request_id, customer),
        ).fetchone()
        if request is None:
            raise RetailError("request_not_found", "Không tìm thấy yêu cầu trong tài khoản này.", "so_huu")

        saved = json.loads(request["details"])
        quote = saved["quote"]
        confirmed_at = request["confirmed_at"]
        # Nếu mã yêu cầu đã xác nhận, dùng lại kết quả cũ. Chỉ bản chưa xác nhận mới được kiểm tra lại.
        if confirmed_at is None:
            current = _quote(conn, customer, request["order_id"], quote["action"], saved["selections"],
                             quote["payment_method"]["id"])
            if current != quote:
                raise RetailError("quote_changed", "Chi tiết đã thay đổi. Hãy tạo bản xem trước mới.", "xac_nhan")
            confirmed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            # Cùng giao dịch ghi cả trạng thái đơn và thời điểm xác nhận. Lỗi ở một câu sẽ hoàn tác cả hai.
            conn.execute("UPDATE orders SET status = ? WHERE id = ? AND customer_id = ?",
                         (quote["expected_status"], request["order_id"], customer))
            conn.execute("UPDATE retail_requests SET confirmed_at = ? WHERE id = ?", (confirmed_at, request_id))

    return {**quote, "request_id": request_id, "request_status": "confirmed", "confirmed_at": confirmed_at,
            "order_status": quote["expected_status"]}
