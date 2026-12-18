"""Buổi 10. Dùng SQLite thật trong thư mục tạm và không tải model."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from trustrag import cli
from trustrag.conversation import chat_turn, rewrite
from trustrag.memory import Memory
from trustrag.prompt import NO_INFO
from trustrag.rag import RAG


@pytest.fixture
def database():
    # Mỗi test dùng một DB riêng, không ghi vào lịch sử của người học.
    with TemporaryDirectory() as folder:
        yield Path(folder) / "test.sqlite3"


def test_cli_restart_and_isolation(database, capsys, monkeypatch):
    # Tạo chỉ mục TF-IDF thật với đơn giá khác tài liệu mẫu để bắt lỗi gắn cứng số tiền.
    docs = database.parent / "docs"
    docs.mkdir()
    (docs / "travel.md").write_text("Mức khoán tiền ăn trong nước là 420.000 đồng mỗi ngày công tác.", encoding="utf8")
    monkeypatch.setattr(cli, "DOCS", docs)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    base = ["--backend", "tfidf", "--store", str(database.parent)]
    cli.main([*base, "build"])
    capsys.readouterr()

    def run(session, question):
        # Mỗi lần gọi CLI đều nạp lại RAG và mở lại SQLite.
        cli.main([*base, "chat", "--session", session, "--db", str(database), question])
        return json.loads(capsys.readouterr().out)

    session = "An's chat"
    run(session, "Mức tiền ăn công tác trong nước là bao nhiêu?")
    assert run("Bình", "Vậy nếu đi 5 ngày thì sao?")["route"] == "clarify"
    result = run(session, "Vậy nếu đi 5 ngày thì sao?")
    assert "2.100.000" in result["answer"] and result["route"] == "meal_days"
    assert "trong nước" in result["standalone"]
    assert run(session, "Còn nước ngoài thì sao?")["answer"] == NO_INFO
    assert run(session, "Vậy 2 ngày thì bao nhiêu?")["answer"] == NO_INFO
    rows = Memory(database).history(session, 3)
    assert rows[0]["sources"] == result["sources"] and rows[2]["sources"] == []
    assert "nước ngoài" in rows[2]["standalone"]
    assert len(Memory(database).history("Bình")) == 1


def test_switch_topic_and_amount():
    # Chuyển chủ đề thì bỏ ngữ cảnh tiền ăn. Khi đổi tiền chỉ giữ một con số.
    old = [{"standalone": "Tiền ăn trong nước bao nhiêu?"}]
    new = "Đơn mua thiết bị 120 triệu phải trình cho bên nào?"
    assert rewrite(new, old) == (new, "standalone")
    old.append({"standalone": new})
    assert rewrite("Vậy đi 5 ngày thì sao?", old)[1] == "clarify"
    query, route = rewrite("Còn 99,5 triệu thì sao?", old)
    assert route == "purchase_amount" and "99,5" in query and "120" not in query


def test_failure_and_conflict(database):
    # Không ghi nửa lượt nếu truy xuất lỗi hoặc phiên đã đổi trong lúc xử lý.
    memory = Memory(database)
    with pytest.raises(AttributeError):
        chat_turn(RAG(None, None), memory, "A", "Hỏi")
    assert memory.history("A") == []
    result = {"answer": "Ví dụ", "sources": []}
    memory.append("A", "Q", "Q", result, "standalone", None)
    with pytest.raises(RuntimeError):
        memory.append("A", "Q2", "Q2", result, "standalone", None)
    assert len(memory.history("A")) == 1


def test_llm_window(database):
    # Chỉ lấy ba lượt gần nhất cho bước viết lại dù cơ sở dữ liệu lưu nhiều hơn.
    memory = Memory(database)
    rag = SimpleNamespace(ask=lambda q, **kwargs: {"answer": "Đã trả lời", "sources": []})
    for i in range(5):
        chat_turn(rag, memory, "A", f"Câu {i}")
    def rewrite_local(question, history):
        assert [r["question"] for r in history] == ["Câu 2", "Câu 3", "Câu 4"]
        return "Nhân viên có bao nhiêu ngày phép?"
    out = chat_turn(rag, memory, "A", "Vậy thì sao?", SimpleNamespace(rewrite=rewrite_local))
    assert out["route"] == "llm_rewrite" and "ngày phép" in out["standalone"]
