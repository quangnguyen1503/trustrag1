"""Test nhanh với SQLite thật và đầu ra Qwen giả lập, không cần file GGUF."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest

from trustrag import cli, retail
from trustrag.order_tools import ask_order

AN = "an@example.test"
CALL = {"name": "get_order", "arguments": {"order_id": "#1042"}}


@pytest.fixture
def database_path():
    # Tách từng ca khỏi thư mục pytest-of-Admin bị khóa trên Windows.
    with TemporaryDirectory(prefix="trustrag-tool-") as folder:
        yield Path(folder) / "orders.sqlite3"


def test_cli_order_tool(database_path, monkeypatch, capsys):
    # Giả lập hai lượt Qwen để kiểm tra cả CLI, truy vấn thật và dữ liệu chuyển cho model.
    db = database_path
    retail.init_demo(db)
    model = Mock()
    model.structured.side_effect = [CALL, {"view": "summary"}]
    monkeypatch.setattr("trustrag.retail_cli.LocalLLM", lambda: model)
    assert cli.main(["retail", "--db", str(db), "ask-order", "--email", AN,
                     "Xem đơn #1042", "--trace"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["answer"] == "Đơn #1042 đã giao. Đơn gồm 1 × Cốc màu trắng, 2 × Áo thun cỡ S."
    data = model.structured.call_args.args[1]["get_order"]
    assert data == out["trace"]["tool_result"]
    assert set(data) == {"order_id", "status", "items"}
    assert AN not in str(model.structured.call_args_list)
    with closing(retail._connect(db, read_only=True)) as conn:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("UPDATE orders SET status='pending'")


@pytest.mark.parametrize("question", ["Đã giao chưa?", "Xem #1042 và #1043"])
def test_ambiguous_question(database_path, question):
    # Không chạy model khi chưa biết cần xem đơn nào.
    model = Mock()
    assert ask_order(model, database_path, AN, question)["route"] == "clarify"
    model.structured.assert_not_called()


@pytest.mark.parametrize("proposal", [
    None, {"name": "confirm", "arguments": {"order_id": "#1042"}},
    {"name": "get_order", "arguments": {"order_id": "#1043"}},
    {"name": "get_order", "arguments": {"order_id": "#1042", "email": AN}},
])
def test_block_invalid_call(database_path, proposal):
    # DB chưa tồn tại. Nếu lọt tới SQLite, test sẽ gặp lỗi database_missing.
    model = Mock()
    model.structured.return_value = proposal
    assert ask_order(model, database_path, AN, "Xem #1042")["route"] == "blocked"


def test_wrong_customer(database_path):
    # Bình nhập email An trong câu hỏi cũng không được xem đơn của An.
    db = database_path
    retail.init_demo(db)
    model = Mock()
    model.structured.return_value = CALL
    out = ask_order(model, db, "binh@example.test", "Xem #1042 của an@example.test", trace=True)
    assert out["route"] == "not_found"
    assert "tool_result" not in out["trace"]
    model.structured.assert_called_once()
