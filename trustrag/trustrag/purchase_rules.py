"""Đối chiếu khoảng tiền và tìm bằng chứng cho câu hỏi về mua sắm."""

import re
from decimal import Decimal

from .chunking import split_sentences

_AMOUNT = r"([0-9]+(?:[,.][0-9]+)?)\s+triệu(?:\s+đồng)?\b"
_QUESTION_AMOUNT = re.compile(rf"(?<![\w+.,-]){_AMOUNT}", re.IGNORECASE)
_PURCHASE = re.compile(r"\b(?:mua|đặt hàng|chi)\b", re.IGNORECASE)
_QUOTES = re.compile(r"\bbáo giá\b", re.IGNORECASE)
_APPROVAL = re.compile(r"\b(?:duyệt|trình cho|thông qua)\b", re.IGNORECASE)
_ADVANCE = re.compile(r"\b(?:tạm\s+ứng|ứng\s+trước)\b", re.IGNORECASE)
_PROCUREMENT_CONTEXT = re.compile(r"\b(?:mua|đặt\s+hàng|nhà\s+cung\s+cấp)\b", re.IGNORECASE)
_COMPARISON = re.compile(r"\b(?:dưới|trên|hơn|từ|đến|ít nhất|tối đa|khoảng)\s*$", re.IGNORECASE)
_POLICY_RULE = re.compile(
    rf"\bkhoản mua sắm\s+(?:(dưới|trên)\s+{_AMOUNT}|từ\s+{_AMOUNT}\s+đến\s+{_AMOUNT})([^.!?\n]*)",
    re.IGNORECASE,
)


def _million(text: str) -> Decimal:
    # Decimal so sánh số tiền chính xác và chấp nhận cả 99,5 lẫn 99.5 triệu.
    return Decimal(text.replace(",", "."))


def _contains_amount(rule: re.Match, amount: Decimal) -> bool:
    # groups() lấy phần đã bắt trong regex. Mốc lấy từ văn bản, không gắn cứng 20 hay 100 vào code.
    operator, edge, lower, upper, _ = rule.groups()
    if operator == "dưới":
        return amount < _million(edge)
    if operator == "trên":
        return amount > _million(edge)
    # Trong tài liệu mẫu, cụm "từ ... đến ..." gồm cả hai đầu mút.
    return _million(lower) <= amount <= _million(upper)


def prioritize_purchase_rules(question: str, hits: list[tuple[dict, float]]) -> list[tuple[dict, float]]:
    # Chỉ áp dụng cho câu mua sắm hỏi về duyệt hoặc báo giá với đúng một số tiền cụ thể.
    intents = [intent for intent in (_QUOTES, _APPROVAL) if intent.search(question)]
    amounts = list(_QUESTION_AMOUNT.finditer(question))
    if not _PURCHASE.search(question) or not intents or len(amounts) != 1:
        return hits
    match = amounts[0]
    if _COMPARISON.search(question[:match.start()]):
        return hits
    amount = _million(match[1])

    def matches(hit: tuple[dict, float]) -> bool:
        # Một chunk có thể chứa nhiều quy định. Chỉ ưu tiên nếu cùng một câu khớp tiền và loại thông tin.
        chunk, _ = hit
        if chunk.get("doc") != "mua_sam":
            return False
        return any(
            _contains_amount(rule, amount) and all(intent.search(rule[5]) for intent in intents)
            for rule in _POLICY_RULE.finditer(chunk["text"].lower())
        )

    # Python giữ thứ tự reranker trong từng nhóm khớp hoặc chưa khớp. Không đổi danh sách ứng viên.
    return sorted(hits, key=matches, reverse=True)


def asks_about_purchase_advance(question: str) -> bool:
    # Câu hỏi cần nói cả về mua hàng lẫn tạm ứng. Ví dụ tạm ứng lương thuộc nghiệp vụ khác.
    return bool(_PROCUREMENT_CONTEXT.search(question) and _ADVANCE.search(question))


def purchase_advance_sources(hits: list[tuple[dict, float]]) -> list[tuple[dict, float]]:
    # Chỉ dùng đoạn có câu nói trực tiếp về tạm ứng mua hàng. Thanh toán sau nghiệm thu là bước khác.
    return [
        (chunk, score)
        for chunk, score in hits
        if any(
            _ADVANCE.search(sentence)
            and (chunk.get("doc") == "mua_sam" or _PROCUREMENT_CONTEXT.search(sentence))
            for sentence in split_sentences(chunk["text"])
        )
    ]
