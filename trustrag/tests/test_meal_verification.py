"""Kiểm tra luồng RAG với điểm giả lập để không phụ thuộc vào trọng số."""

from types import SimpleNamespace

from trustrag.evidence_verifier import decide
from trustrag.prompt import NO_INFO
from trustrag.rag import RAG


LOCAL = "Mức khoán tiền ăn trong nước là 300.000 đồng mỗi ngày công tác."
ABROAD = "Mức khoán tiền ăn ở nước ngoài là 720.000 đồng mỗi ngày công tác."
QUESTION = "Phụ cấp ăn cho chuyến công tác quốc tế là bao nhiêu?"


def make_rag(texts, threshold=0.8):
    # Cố tình cho model đồng ý cả khi sai phạm vi để kiểm tra lớp bảo vệ bằng Python.
    def verify(premise, hypothesis, threshold):
        return decide({"entailment": 0.9, "neutral": 0.09, "contradiction": 0.01}, threshold)

    rag = RAG(None, None, use_llm=False, meal_verifier=SimpleNamespace(verify=verify),
              nli_threshold=threshold)
    rag.retrieve = lambda question: [({"text": text, "id": str(i)}, 0.9) for i, text in enumerate(texts)]
    return rag


def test_wrong_scope_even_if_model_agrees():
    # object() không có get. Nếu RAG đọc cache trước khi kiểm tra, test sẽ lỗi.
    rag = make_rag([LOCAL, LOCAL])
    rag.cache = object()
    result = rag.ask(QUESTION, include_context=True)
    assert result["answer"] == NO_INFO and result["sources"] == []
    assert len(result["context"]) == 2
    checks = result["verification"]["checks"]
    assert len(checks) == 1 and "nước ngoài" in checks[0]["hypothesis"]
    assert checks[0]["supported"] and not checks[0]["scope_ok"]


def test_use_second_source():
    # Nguồn trích dẫn [1] phải trỏ tới đoạn chứa mức tiền quốc tế.
    result = make_rag([LOCAL, ABROAD]).ask(QUESTION)
    assert "720.000" in result["answer"] and result["sources"][0]["id"] == "1"
    assert result["verification"]["reason"] == "accepted"


def test_threshold_blocks_even_with_correct_scope():
    # Ngưỡng cao hơn điểm model thì không được trả lời.
    result = make_rag([LOCAL], 0.95).ask("Tiền ăn công tác bao nhiêu?")
    assert result["answer"] == NO_INFO
    assert result["verification"]["reason"] == "nli_rejected"


def test_disabled_or_unrelated_uses_original_flow():
    # Không ảnh hưởng các nghiệp vụ khác hoặc luồng cũ khi tắt tính năng.
    rag = make_rag([LOCAL])
    assert "verification" not in rag.ask("Đơn mua thiết bị 120 triệu phải trình cho bên nào?")
    rag.meal_verifier = None
    assert rag.ask(QUESTION)["answer"] == LOCAL + " [1]"


def test_no_rate_found():
    # Cùng chủ đề nhưng thiếu định mức thì không lấy đại đoạn đầu tiên.
    result = make_rag(["Vé máy bay được thanh toán theo hạng phổ thông."]).ask(QUESTION)
    assert result["answer"] == NO_INFO
    assert result["verification"]["reason"] == "no_rate"
