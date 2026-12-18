"""Test luật kiểm tra trích dẫn độc lập với độ chính xác của mDeBERTa."""

from types import SimpleNamespace

import pytest

from buoi_8_citations import saved_chunks
from trustrag.citation_audit import audit_answer, split_claims
from trustrag.evidence_verifier import decide
from trustrag.prompt import NO_INFO, build_prompt


def test_split_and_deduplicate():
    # Số tiền và dấu chấm trước nguồn không làm đứt câu.
    assert list(split_claims("Trần 1.200.000 đồng. [1] [2] Ý khác [2] [2].")) == [
        ("Trần 1.200.000 đồng", [1, 2]), ("Ý khác", [2])]


def test_exact_sources_and_missing_citation():
    # Dù nguồn 2 đúng, vẫn cần đánh dấu nguồn 1 sai và câu sau thiếu nguồn.
    calls = []

    def verify(p, h, threshold):
        calls.append((p, h))
        value = 0.9 if p == "B" else 0.1
        return decide({"entailment": value, "neutral": 1 - value}, threshold)

    chunks = [{"id": c, "text": c} for c in "ABC"]
    result = audit_answer("Ý đầu [2] [1]. Ý sau.", chunks, SimpleNamespace(verify=verify))
    assert calls == [("B", "Ý đầu"), ("A", "Ý đầu")]
    assert result["status"] == "review"
    assert result["claims"][1]["status"] == "missing_citation"
    assert audit_answer("Ý đầu [2].", chunks, SimpleNamespace(verify=verify))["status"] == "supported"


@pytest.mark.parametrize("raw", ["Sai [0].", "Sai [2]."])
def test_bad_reference_never_calls_model(raw):
    # Nếu vô tình gọi model, None.verify sẽ làm test thất bại.
    result = audit_answer(raw, [{"id": "a", "text": "A"}], None)
    assert result["claims"][0]["checks"][0]["status"] == "invalid_reference"


def test_refusal_and_empty():
    # Không tính câu từ chối là một kết luận đúng.
    assert audit_answer(NO_INFO, [], None)["status"] == "refusal"
    assert audit_answer("", [], None)["status"] == "review"


def test_saved_sources():
    # Dùng đúng văn bản trong prompt, kiểm tra số thứ tự trước khi ghép ID.
    prompt = build_prompt("Hỏi?", [{"doc": "a", "text": "Đoạn mẫu."}])
    case = {"user_prompt": prompt, "source_ids": ["a#0"]}
    assert saved_chunks(case) == [{"id": "a#0", "text": "Đoạn mẫu."}]
    with pytest.raises(ValueError):
        saved_chunks(dict(case, source_ids=[]))
