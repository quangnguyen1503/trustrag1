import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from trustrag import cli, retail


AN = "an@example.test"
BINH = "binh@example.test"


@pytest.fixture
def db():
    # Mỗi ca có dữ liệu mẫu riêng để trạng thái đơn từ ca trước không ảnh hưởng ca sau.
    with TemporaryDirectory(prefix="trustrag-retail-") as directory:
        path = Path(directory) / "retail.sqlite3"
        retail.init_demo(path)
        # pytest dùng đường dẫn này trong ca kiểm thử. Thư mục được dọn khi ca kết thúc.
        yield path


def test_cli_previews_partial_return_then_confirms_once(db, capsys):
    # Đi từ xem trước đến xác nhận qua CLI. Kiểm tra trả một áo và thử gửi lại cùng mã yêu cầu.
    base = ["retail", "--db", str(db)]
    assert cli.main([*base, "preview", "--email", AN, "#1042", "--action", "return",
                     "--item", "TEE-S", "--payment", "GIFT-AN"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["refund_cents"] == 2500  # Hoàn theo giá tại lúc mua.
    assert preview["items"][0]["quantity"] == 1
    assert preview["request_status"] == "awaiting_confirmation"
    assert retail.order_details(db, AN, "#1042")["status"] == "delivered"

    # Thử thiếu xác nhận và sai chủ yêu cầu, rồi kiểm tra cả hai đều giữ đơn ở trạng thái đã giao.
    request_id = preview["request_id"]
    assert cli.main([*base, "confirm", "--email", AN, request_id]) == 1
    assert json.loads(capsys.readouterr().err)["error"] == "confirmation_required"
    assert cli.main([*base, "confirm", "--email", BINH, request_id, "--yes"]) == 1
    assert json.loads(capsys.readouterr().err)["error"] == "request_not_found"
    assert retail.order_details(db, AN, "#1042")["status"] == "delivered"

    assert cli.main([*base, "confirm", "--email", AN, request_id, "--yes"]) == 0
    confirmed = json.loads(capsys.readouterr().out)
    assert confirmed["order_status"] == "return requested"
    assert confirmed == retail.confirm(db, AN, request_id, yes=True)
    retail.init_demo(db)
    assert retail.order_details(db, AN, "#1042")["status"] == "return requested"
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM retail_requests WHERE confirmed_at IS NOT NULL").fetchone() == (1,)


# pytest gọi cùng một hàm kiểm thử cho mỗi dòng tham số, mỗi dòng có mã lỗi mong đợi riêng.
@pytest.mark.parametrize(("order", "action", "items", "payment", "code"), [
    ("#2042", "return", ["MUG-W"], "CARD-AN", "order_not_found"),
    ("#1043", "return", ["TEE-S"], "CARD-AN", "order_not_delivered"),
    ("#1042", "return", ["TEE-S"] * 3, "CARD-AN", "item_quantity_unavailable"),
    ("#1042", "return", ["MUG-B"], "CARD-AN", "item_quantity_unavailable"),
    ("#1042", "return", ["TEE-S"], "PAYPAL-AN", "invalid_refund_method"),
    ("#1042", "return", ["TEE-S"], "CARD-BINH", "payment_not_found"),
    ("#1042", "exchange", ["TEE-S=MUG-B"], "CARD-AN", "invalid_replacement"),
    ("#1042", "exchange", ["TEE-S=TEE-XL"], "CARD-AN", "invalid_replacement"),
    ("#1042", "exchange", ["TEE-S=TEE-S"], "CARD-AN", "invalid_replacement"),
    ("#1042", "exchange", ["TEE-S=TEE-M"], "GIFT-AN", "insufficient_gift_balance"),
])
def test_invalid_requests_leave_database_unchanged(db, order, action, items, payment, code):
    # pytest.raises yêu cầu hàm phát sinh RetailError. Sau đó kiểm tra đúng mã và SQLite chưa có yêu cầu.
    with pytest.raises(retail.RetailError) as error:
        retail.preview(db, AN, order, action, items, payment)
    assert error.value.code == code
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM retail_requests").fetchone() == (0,)


def test_exchange_calculates_difference_and_requires_requote_if_price_changes(db):
    # Kiểm tra cả tiền trả thêm lẫn tiền hoàn. Một nhánh thay giá giữa xem trước và xác nhận.
    quote = retail.preview(db, AN, "#1042", "exchange", ["TEE-S=TEE-M", "TEE-S=TEE-L"], "GIFT-AN")
    assert quote["charge_cents"] == 400  # (3300 - 2500) + (2100 - 2500)
    # Giả lập danh mục cập nhật sau khi khách xem giá để kiểm tra việc tính lại lúc xác nhận.
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE variants SET price_cents = 3200 WHERE id = 'TEE-M'")
    with pytest.raises(retail.RetailError) as error:
        retail.confirm(db, AN, quote["request_id"], yes=True)
    assert error.value.code == "quote_changed"
    assert retail.order_details(db, AN, "#1042")["status"] == "delivered"

    cheaper = retail.preview(db, AN, "#1044", "exchange", ["TEE-S=TEE-L"], "PAYPAL-AN")
    assert cheaper["refund_cents"] == 400
    confirmed = retail.confirm(db, AN, cheaper["request_id"], yes=True)
    assert confirmed["order_status"] == "exchange requested"
    assert retail.order_details(db, AN, "#1044")["status"] == "exchange requested"


def test_concurrent_confirmation_can_only_change_order_once(db):
    # Tạo hai bản hợp lệ trên cùng một đơn, rồi cho hai luồng xác nhận cùng lúc.
    drafts = [retail.preview(db, AN, "#1042", action, items, "CARD-AN")["request_id"] for action, items in
              [("return", ["TEE-S"]), ("exchange", ["TEE-S=TEE-M"])]]

    def attempt(request_id):
        # Hàm chạy trong mỗi luồng. Trả trạng thái thành công hoặc mã lỗi để test so sánh hai kết quả.
        try:
            return retail.confirm(db, AN, request_id, yes=True)["request_status"]
        except retail.RetailError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, drafts)) == ["confirmed", "order_not_delivered"]
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM retail_requests WHERE confirmed_at IS NOT NULL").fetchone() == (1,)


def test_retail_policy_uses_its_own_sources(capsys):
    # Hỏi chính sách qua CLI và kiểm tra nguồn trả về trỏ đúng tệp hoàn tiền của mô-đun retail.
    assert cli.main(["--backend", "tfidf", "retail", "policy",
                     "Phương thức thanh toán gốc nhận tiền hoàn khi trả hàng?"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["sources"][0]["path"] == "data/retail/policy/hoan_tien.md"
