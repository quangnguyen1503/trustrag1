"""Buổi 7. Kiểm tra điều kiện so sánh A/B bằng model giả."""

from types import SimpleNamespace

import pytest

from buoi_7_prompt import compare
from trustrag import cli
from trustrag.local_llm import LocalLLM
from trustrag.prompt import NO_INFO


def test_same_question_sources_and_no_answer_leak():
    # Ghi lại messages thực sự được truyền tới Qwen, không đưa đáp án vào prompt.
    calls = []

    def chat(**kwargs):
        calls.append(kwargs)
        return {"choices": [{"finish_reason": "stop", "message": {"content": "Có [1]"}}]}

    model = LocalLLM()
    model.model = SimpleNamespace(create_chat_completion=chat)
    case = {"id": "x", "question": "Hỏi gì?", "expected_answer": "ĐÁP ÁN ẨN",
            "retrieved_chunks": [{"id": "a", "doc": "a", "text": "Nguồn mẫu."}]}
    report = compare(case, model)
    a, b = calls
    assert a["messages"][1] == b["messages"][1]
    assert a["messages"][0] != b["messages"][0]
    assert "ĐÁP ÁN ẨN" not in str(calls)
    assert report["runs"]["grounded"]["answer"] == "Có [1]"


@pytest.mark.parametrize("raw,stop,reason", [
    (NO_INFO, "stop", "model_refusal"),
    ("Thiếu nguồn", "stop", "invalid_citation"),
    ("Câu dở [1]", "length", "length"),
])
def test_trace(raw, stop, reason):
    # Cùng một câu từ chối cuối cùng có thể do ba nguyên nhân.
    model = LocalLLM()
    model.model = SimpleNamespace(create_chat_completion=lambda **kw: {
        "choices": [{"finish_reason": stop, "message": {"content": raw}}]})
    assert model.inspect_generation("Hỏi", 1, "base") == dict(raw=raw, answer=NO_INFO, reason=reason)


def test_style_requires_local_model():
    # Không cho chọn prompt local nếu người dùng chỉ trích đoạn.
    with pytest.raises(SystemExit):
        cli.main(["ask", "Ví dụ", "--prompt-style", "grounded"])
