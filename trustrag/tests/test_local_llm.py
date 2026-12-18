"""Kiểm tra luồng sinh cục bộ mà không cần tải model hoặc gửi dữ liệu ra ngoài."""

from types import SimpleNamespace

import pytest

from trustrag import cli
from trustrag.local_llm import LocalLLM, check_answer
from trustrag.prompt import NO_INFO
from trustrag.rag import RAG


def test_local_generation_and_sources(monkeypatch):
    # Dù máy có khóa API, chọn local vẫn phải gọi model cục bộ.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    calls = []

    def generate(prompt, count):
        # Lưu prompt để xác nhận cả hai đoạn được đưa vào theo thứ tự.
        calls.append((prompt, count))
        return "Gửi đơn trước 3 ngày. [2]"

    rag = RAG(None, None, local_llm=SimpleNamespace(generate=generate))
    rag.retrieve = lambda question: [
        ({"doc": "a", "text": "Đơn nghỉ", "id": "a#0"}, 0.6),
        ({"doc": "b", "text": "Gửi đơn trước 3 ngày.", "id": "b#0"}, 0.5),
    ]
    out = rag.ask("Khi nào gửi đơn?")
    prompt, count = calls[0]
    assert count == 2 and "[2] (b)" in prompt and "Khi nào gửi đơn?" in prompt
    assert out["answer"].endswith("[2]") and out["sources"][1]["id"] == "b#0"
    assert out["local_llm_called"] and not rag.use_llm
    rag.min_score = 0.7
    assert not rag.ask("Khi nào gửi đơn?")["local_llm_called"]
    assert len(calls) == 1


@pytest.mark.parametrize("text", ["", "Thiếu nguồn", "Sai [0]", "Sai [1] [3]", NO_INFO + " [1]"])
def test_reject_invalid_sources(text):
    # Có hai nguồn, vì vậy số hợp lệ là 1 và 2.
    assert check_answer(text, 2) == NO_INFO


def test_local_refusal_keeps_diagnostic_context():
    # Giữ đoạn đã tìm để đánh giá, bỏ nguồn trả lời khi model từ chối.
    local = LocalLLM()
    local.model = SimpleNamespace(create_chat_completion=lambda **kwargs: {
        "choices": [{"finish_reason": "stop", "message": {"content": "Thiếu nguồn"}}]})
    rag = RAG(None, None, local_llm=local)
    rag.retrieve = lambda question: [({"doc": "x", "id": "x#0", "text": "Ví dụ"}, 0.5)]
    out = rag.ask("Câu hỏi", include_context=True)
    assert out["answer"] == NO_INFO and out["sources"] == []
    assert out["local_llm_called"] and out["context"][0]["id"] == "x#0"


def test_modes_are_exclusive():
    # CLI phải báo lỗi trước khi nạp model nếu chọn hai chế độ đối lập.
    with pytest.raises(SystemExit):
        cli.main(["eval-answers", "--use-llm", "--local-llm"])
    with pytest.raises(SystemExit):
        cli.main(["ask", "Ví dụ", "--extract", "--local-llm"])
