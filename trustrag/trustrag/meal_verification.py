"""Buổi 4. Kiểm tra mức tiền ăn theo ngày, giữ đúng phạm vi người dùng hỏi."""

import re

from .chunking import split_sentences
from .prompt import NO_INFO


# Chỉ nhận mẫu định mức theo ngày như trong tài liệu công tác phí.
# Dùng nhóm có tên để đọc phạm vi và số tiền, không gắn cứng giá trị vào code.
_RATE = re.compile(
    r"Mức khoán tiền ăn (?P<scope>trong nước|nước ngoài|ở nước ngoài) là "
    r"(?P<amount>\d+(?:\.\d{3})*) đồng mỗi ngày(?: công tác)?[.]?", re.I
)


def asks_meal_rate(question: str) -> bool:
    """Chọn câu hỏi định mức. Tính tổng nhiều ngày là bài toán khác."""
    text = question.lower()
    return bool(
        re.search(r"\b(?:tiền ăn|phụ cấp ăn|khoán ăn)\b", text)
        and re.search(r"\b(?:bao nhiêu|mức|mấy đồng)\b", text)
        and not re.search(r"\b(?:tổng|nhiều ngày|\d+ ngày)\b", text)
    )


def verify_meal_rate(question, hits, verifier, threshold, *, days=None):
    """Duyệt theo thứ hạng. Chỉ trả câu đã kiểm tra và đúng nguồn chứa câu đó."""
    text = question.lower()
    foreign = bool(re.search(r"\b(?:nước ngoài|quốc tế|hải ngoại)\b", text))
    domestic = bool(re.search(r"\b(?:trong nước|nội địa)\b", text))
    checks = []
    if foreign and domestic:
        return NO_INFO, [], {"reason": "multiple_scopes", "checks": checks}
    requested = "ở nước ngoài" if foreign else "trong nước" if domestic else None
    seen = set()
    for chunk, score in hits:
        for premise in split_sentences(chunk["text"]):
            # Hai chunk có thể trùng câu vì overlap. Chỉ chấm mỗi câu một lần.
            match = _RATE.fullmatch(premise)
            if not match or premise in seen:
                continue
            seen.add(premise)
            source_scope = "trong nước" if match["scope"].lower() == "trong nước" else "ở nước ngoài"
            # Câu hỏi chung được trả lời kèm phạm vi của nguồn. Nếu có yêu cầu cụ thể,
            # phải đưa yêu cầu đó vào H, tránh lấy nguyên P làm H như lượt 4 buổi 3.
            scope = requested or source_scope
            hypothesis = f"Mức khoán tiền ăn {scope} là {match['amount']} đồng/ngày."
            scope_ok = scope == source_scope
            # Trong chat, có thể dùng luật trích định mức mà chưa bật NLI.
            # Nếu bật NLI thì chỉ chấm đơn giá gốc. Python chịu trách nhiệm phép nhân.
            result = verifier.verify(premise, hypothesis, threshold) if verifier is not None else None
            checks.append({"id": chunk["id"], "premise": premise, "hypothesis": hypothesis,
                           "scope_ok": scope_ok, "label": result.label if result else "rule_only",
                           "scores": result.scores if result else None,
                           "supported": result.supported if result else None})
            # Dù model tự tin, vẫn phải khớp điều kiện địa lý.
            if scope_ok and (result is None or result.supported):
                sources = [{"id": chunk["id"], "score": score}]
                if days is not None:
                    rate = int(match["amount"].replace(".", ""))
                    total = f"{rate * days:,}".replace(",", ".")
                    answer = f"Tiền ăn cho {days} ngày công tác {scope} là {match['amount']} × {days} = {total} đồng [1]."
                    return answer, sources, {"reason": "calculated", "checks": checks}
                return hypothesis + " [1]", sources, {"reason": "accepted", "checks": checks}

    # Tách lý do từ chối để biết nên xem lại truy xuất, phạm vi hay điểm NLI.
    reason = "no_rate"
    if checks:
        reason = "nli_rejected" if any(c["scope_ok"] for c in checks) else "scope_mismatch"
    return NO_INFO, [], {"reason": reason, "checks": checks}
