"""Buổi 10. Biến câu nối tiếp thành câu độc lập trước khi truy xuất tài liệu."""

import re


MEAL = re.compile(r"\b(?:tiền ăn|phụ cấp ăn|khoán ăn)\b", re.I)
DAYS = re.compile(r"(?<![\d.,-])\b([1-9]\d{0,3})\s+ngày\b", re.I)
AMOUNT = re.compile(r"\b\d+(?:[.,]\d+)?\s+triệu\b", re.I)
FOREIGN = re.compile(r"\b(?:nước ngoài|quốc tế|hải ngoại)\b", re.I)
DOMESTIC = re.compile(r"\b(?:trong nước|nội địa)\b", re.I)
CLARIFY = "Bạn muốn tính khoản nào và áp dụng cho trường hợp nào?"


def rewrite(question, history, rewriter=None):
    """Ưu tiên thông tin mới. Mẫu đơn giản chỉ cần câu độc lập ngay trước đó."""
    previous = history[-1]["standalone"] if history else ""
    text = question.lower().strip(" ?.!")
    # Nhận câu ngắn như 'Vậy nếu đi 5 ngày thì sao?', tránh nhầm với nghỉ phép 5 ngày.
    duration = re.fullmatch(
        r"(?:(?:vậy|còn|nếu|tôi|đi|công tác|trong nước|nước ngoài|quốc tế|thế|là)\s+)*"
        r"\d+\s+ngày(?:\s+(?:trong nước|nước ngoài|quốc tế))?(?:\s+(?:thì )?(?:sao|bao nhiêu(?: tiền)?))?", text)
    scope_only = re.fullmatch(r"(?:(?:vậy|còn|nếu|đi|công tác|ở)\s+)*(trong nước|nước ngoài|quốc tế)(?: thì sao)?", text)
    if duration or scope_only:
        if not MEAL.search(previous):
            # Một khoảng thời gian cũng có thể thuộc chủ đề nghỉ phép. Không tự gán tiền ăn.
            if rewriter and previous:
                revised = rewriter.rewrite(question, history)
                if revised:
                    return revised, "llm_rewrite"
            return "", "clarify"
        # Đổi phạm vi nếu người dùng vừa nói rõ. Nếu không thì giữ phạm vi của lượt trước.
        scope_text = text if FOREIGN.search(text) or DOMESTIC.search(text) else previous
        scope = "nước ngoài" if FOREIGN.search(scope_text) else "trong nước" if DOMESTIC.search(scope_text) else ""
        days = DAYS.search(text if duration else previous)
        if duration and not days:
            return "", "clarify"
        trip = f"đi công tác {scope}".strip()
        if days:
            return f"Tổng tiền ăn khi {trip} {days[1]} ngày là bao nhiêu?", "meal_days"
        return f"Mức khoán tiền ăn khi {trip} là bao nhiêu?", "meal_scope"

    # Thay số tiền cũ, không nối cả hai số làm bộ so khớp khoảng tiền bị nhầm.
    if re.fullmatch(r"(?:(?:vậy|còn|nếu|là)\s+)*\d+(?:[.,]\d+)? triệu(?: đồng)?(?: thì sao)?", text):
        if len(AMOUNT.findall(previous)) == 1 and re.search(r"\b(?:mua|đặt hàng|chi)\b", previous, re.I):
            return AMOUNT.sub(AMOUNT.search(text)[0], previous), "purchase_amount"
        return "", "clarify"
    # Câu đầy đủ mở chủ đề mới. Không tự nối lịch sử của chủ đề cũ vào câu này.
    if re.match(r"^(?:vậy|thế|còn|nếu vậy|khoản đó|trường hợp đó)\b", text):
        if rewriter and previous:
            rewritten = rewriter.rewrite(question, history)
            if rewritten:
                return rewritten, "llm_rewrite"
        if not re.search(r"tiền ăn|nghỉ phép|mua |mật khẩu|khách sạn|vé máy bay", text):
            return "", "clarify"
    return question, "standalone"


def chat_turn(rag, memory, session, question, rewriter=None):
    """Đọc lịch sử, viết lại, tìm nguồn rồi lưu câu trả lời cùng câu hỏi gốc."""
    question = question.strip()
    if not question:
        raise ValueError("Câu hỏi không được để trống.")
    history = memory.history(session, limit=3)
    standalone, route = rewrite(question, history, rewriter)
    if not standalone:
        result = {"answer": CLARIFY, "sources": []}
    else:
        # Câu trả lời cũ không phải bằng chứng. Luôn tìm lại trong index hiện tại.
        result = rag.ask(standalone, namespace=session, conversational=True)
    previous_id = history[-1]["id"] if history else None
    turn_id = memory.append(session, question, standalone, result, route, previous_id)
    return dict(result, session_id=session, id=turn_id, question=question,
                standalone=standalone, route=route)
