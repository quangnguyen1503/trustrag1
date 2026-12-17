from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from trustrag.prompt import NO_INFO
from trustrag.purchase_rules import prioritize_purchase_rules
from trustrag.rag import RAG


@pytest.mark.parametrize(("question", "expected"), [
    ("Khoản mua 19,5 triệu ai duyệt?", "low"),
    ("Đơn đặt hàng đúng 20 triệu cần tối thiểu mấy báo giá?", "middle"),
    ("Chi đúng 100 triệu thì ai duyệt?", "middle"),
    ("Đơn mua thiết bị 120 triệu phải trình cho bên nào?", "high"),
    ("Khoản mua 50 triệu có phải tạm ứng trước cho nhà cung cấp không?", "low"),
    ("Mua sắm dưới 20 triệu cần mấy báo giá?", "low"),
    ("Khoản mua 50 triệu hay 120 triệu thì ai duyệt?", "low"),
])
def test_prioritize_applicable_purchase_rule(question, expected):
    # Các đoạn mô phỏng đầu ra CrossEncoder, với quy định dưới 20 triệu ở đầu lúc chưa lọc.
    hits = [
        ({"id": "low", "doc": "mua_sam", "text": "Khoản mua sắm dưới 20 triệu đồng cần 1 báo giá và do trưởng phòng duyệt."}, 0.4),
        ({"id": "middle", "doc": "mua_sam", "text": "Khoản mua sắm từ 20 triệu đến 100 triệu đồng cần 3 báo giá và do giám đốc duyệt."}, 0.3),
        ({"id": "high", "doc": "mua_sam", "text": "Khoản mua sắm trên 100 triệu đồng phải thông qua hội đồng mua sắm."}, 0.2),
    ]
    reordered = prioritize_purchase_rules(question, hits)
    assert reordered[0][0]["id"] == expected
    # Reranker chỉ đổi thứ tự. Các ứng viên và điểm cosine gốc vẫn còn đủ.
    assert sorted(reordered, key=lambda hit: hit[1], reverse=True) == hits


def test_amount_range_must_support_the_intent_in_the_same_sentence():
    # Câu đầu đúng số tiền, câu sau nói về duyệt của một khoảng khác. Cả đoạn không được ưu tiên.
    mixed = {"id": "mixed", "doc": "mua_sam",
             "text": "Khoản mua sắm trên 100 triệu đồng cần 3 báo giá. Khoản mua sắm dưới 20 triệu đồng do trưởng phòng duyệt."}
    applicable = {"id": "right", "doc": "mua_sam",
                  "text": "Khoản mua sắm trên 100 triệu đồng do giám đốc duyệt."}
    hits = [(mixed, 0.5), (applicable, 0.2)]
    assert prioritize_purchase_rules("Ai duyệt khoản mua 120 triệu?", hits) == [hits[1], hits[0]]


def test_purchase_advance_abstains_when_chunks_only_describe_settlement(monkeypatch):
    # Giả lập cache từng lưu câu trả lời sai và một chunk cùng chủ đề có cosine cao.
    question = "Mua thiết bị 150 triệu có phải tạm ứng không?"
    wrong = "Phòng kế toán thanh toán cho nhà cung cấp trong vòng 15 ngày làm việc sau khi nghiệm thu."
    chunk = {"id": "mua_sam#3", "doc": "mua_sam", "text": wrong}
    salary = {"id": "luong#0", "doc": "luong", "text": "Nhân viên được tạm ứng lương một lần mỗi tháng."}
    cache = Mock()
    cache.get.return_value = (wrong, 0.95)
    generate = Mock(return_value=wrong)
    monkeypatch.setattr("trustrag.rag.generate", generate)
    rag = RAG(
        SimpleNamespace(chunks=[chunk, salary], search=lambda qvec, k: [(0, 0.9), (1, 0.8)]),
        SimpleNamespace(encode=lambda text: [[1.0]]),
        cache=cache,
        use_llm=True,
    )

    result = rag.ask(question, include_context=True)
    assert result["answer"] == NO_INFO
    assert result["sources"] == []
    assert result["context"] == [{**chunk, "score": 0.9}, {**salary, "score": 0.8}]
    cache.get.assert_not_called()
    cache.put.assert_not_called()
    generate.assert_not_called()


def test_purchase_advance_uses_lower_ranked_chunk_with_direct_evidence():
    # Thêm một điều khoản tạm ứng ở hạng 2 để kiểm tra hệ thống vẫn trả lời khi tìm được bằng chứng.
    chunks = [
        {"id": "mua_sam#3", "doc": "mua_sam", "text": "Kế toán thanh toán sau khi nghiệm thu."},
        {"id": "tam_ung#0", "doc": "tam_ung", "text": "Bên mua phải tạm ứng 30% giá trị đơn mua thiết bị cho nhà cung cấp."},
    ]
    rag = RAG(
        SimpleNamespace(chunks=chunks, search=lambda qvec, k: [(0, 0.9), (1, 0.8)]),
        SimpleNamespace(encode=lambda text: [[1.0]]),
        use_llm=False,
    )

    result = rag.ask("Mua thiết bị 150 triệu có phải tạm ứng không?", include_context=True)
    assert result["answer"] == f"{chunks[1]['text']} [1]"
    assert result["sources"] == [{"id": "tam_ung#0", "score": 0.8}]
    assert [chunk["id"] for chunk in result["context"]] == ["tam_ung#0"]
