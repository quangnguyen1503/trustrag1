"""Buổi 9. Dùng điểm giả để kiểm tra công thức, không cần trọng số."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from buoi_9_eval import evaluate, load_grades, make_template
from trustrag.rag_metrics import score_case, summarize


def example():
    # Chỉ nguồn thứ hai có bằng chứng nhưng câu trả lời dẫn nguồn thứ nhất.
    return dict(id="q", question="Bao nhiêu?", answer="Ba ngày [1].", expected_answer="Ba ngày",
                answerable=True, abstained=False, latency_ms=15, evidence="Ba ngày",
                sources=[{"id": "a"}, {"id": "b"}],
                retrieved_chunks=[{"id": "a", "text": "Không liên quan."},
                                  {"id": "b", "text": "Ba ngày"}])


def test_retrieval_and_wrong_source():
    # Một câu có thể được ngữ cảnh hỗ trợ nhưng dẫn sai đoạn.
    verifier = SimpleNamespace(verify=lambda p, h, t: SimpleNamespace(
        label="neutral", scores={}, supported=p == h))
    row = score_case(example(), verifier)
    m = summarize([row], 2, True)["metrics"]
    assert m["recall@1"]["value"] == 0 and m["recall@2"]["value"] == 1
    assert m["MRR"]["value"] == 0.5
    assert m["citation_coverage"]["value"] == 1
    assert m["faithfulness_nli"]["value"] == 1 and m["citation_precision_nli"]["value"] == 0


def test_empty_denominator_and_refusal():
    # Từ chối đúng không được cộng vào số kết luận có căn cứ.
    row = score_case(dict(example(), answerable=False, abstained=True, sources=[]))
    m = summarize([row], 2, True)["metrics"]
    assert m["correct_refusal"]["value"] == m["end_to_end"]["value"] == 1
    assert m["MRR"]["value"] is None and m["faithfulness_nli"]["value"] is None
    assert m["answer_precision"]["value"] is None


def test_confusion_and_content():
    # Một TP sai nội dung vẫn được tính vào F1 quyết định nhưng không đạt đầu cuối.
    grade = dict(relevant=True, correct=False)
    rows = [score_case(dict(example(), answerable=ok, abstained=skip), grade=None if skip else grade)
            for ok in (True, False) for skip in (True, False)]
    result = summarize(rows, 2, False)
    assert result["counts"] == dict(TP=1, FP=1, FN=1, TN=1)
    assert result["metrics"]["answer_F1"]["value"] == 0.5
    assert result["metrics"]["end_to_end"]["value"] == 0.25


def test_new_answer_needs_new_grade():
    # Không dùng lại điểm cũ khi đổi nội dung với cùng ID.
    grades = {("q", "Bao nhiêu?", "Ba ngày", "Bốn ngày"): dict(relevant=True, correct=False)}
    result = evaluate({"cases": [example()], "k": 2}, grades, None, 0.8)
    assert result["metrics"]["review_coverage"]["value"] == 0
    assert "end_to_end" not in result["metrics"]
    assert result["metrics"]["correct"]["value"] is None


def test_template_and_grades():
    # Tạo phiếu một lần cho cùng đầu ra, bỏ câu từ chối và không ghi đè phiếu cũ.
    with TemporaryDirectory() as directory:
        report = Path(directory) / "run.json"
        sheet = Path(directory) / "review.json"
        report.write_text(json.dumps({"cases": [example(), dict(example(), abstained=True, id="u")]}),
                          encoding="utf-8")
        make_template([report, report], sheet)
        with pytest.raises(FileExistsError):
            make_template([report], sheet)
        with pytest.raises(ValueError):
            load_grades(sheet)
        row, = json.loads(sheet.read_text(encoding="utf-8"))
        row.update(relevant=True, correct=True, note="Đủ ý")
        sheet.write_text(json.dumps([row]), encoding="utf-8")
        result = evaluate({"cases": [example()], "k": 2}, load_grades(sheet), None, 0.8)
        assert result["metrics"]["end_to_end"]["value"] == 1
