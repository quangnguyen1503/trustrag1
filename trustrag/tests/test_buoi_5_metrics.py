"""Kiểm tra phép đếm bằng dữ liệu nhỏ, không cần nạp model."""

from buoi_5_metrics import choose_threshold, evaluate


def test_four_groups():
    # Điểm đúng bằng ngưỡng được qua. Luật có thể từ chối dù cosine rất cao.
    cases = [
        dict(id="a", answerable=True, abstained=False, cosine=0.3),
        dict(id="b", answerable=False, abstained=False, cosine=0.8),
        dict(id="c", answerable=True, abstained=False, cosine=0.2),
        dict(id="d", answerable=False, abstained=True, cosine=0.9),
    ]
    row = evaluate(cases, 0.3)
    assert row["groups"] == {"TP": ["a"], "FP": ["b"], "FN": ["c"], "TN": ["d"]}
    assert row["precision"] == row["recall"] == row["f1"] == 0.5


def test_zero_answers_and_tie():
    # Nếu không trả lời câu nào thì vẫn tính được báo cáo theo quy ước của bài.
    cases = [dict(id="a", answerable=True, abstained=False, cosine=0.3)]
    row = evaluate(cases, 0.9)
    assert row["precision"] == row["recall"] == row["f1"] == 0
    assert choose_threshold([row, evaluate(cases, 0.3), evaluate(cases, 0.2)])["threshold"] == 0.2
