"""Dùng điểm giả lập để kiểm tra quy tắc mà không cần tải model."""

import pytest

from trustrag.evidence_verifier import decide


def test_threshold_boundary():
    # Điểm bằng ngưỡng vẫn đạt. Tăng ngưỡng thì nhãn giữ nguyên nhưng quyết định đổi.
    scores = {"neutral": 0.15, "contradiction": 0.05, "entailment": 0.8}
    assert decide(scores, 0.8).supported
    result = decide(scores, 0.81)
    assert result.label == "entailment"
    assert not result.supported


@pytest.mark.parametrize("winner", ["neutral", "contradiction"])
def test_other_labels_are_not_support(winner):
    # Ngưỡng thấp cũng không được chấp nhận nếu entailment thua nhãn khác.
    scores = {"entailment": 0.3, "neutral": 0.1, "contradiction": 0.1}
    scores[winner] = 0.6
    assert not decide(scores, 0.2).supported


@pytest.mark.parametrize("threshold", [-0.1, 1.1])
def test_invalid_threshold(threshold):
    # Phát hiện nhập nhầm thang điểm trước khi sử dụng kết quả.
    with pytest.raises(ValueError):
        decide({"entailment": 1.0}, threshold)
