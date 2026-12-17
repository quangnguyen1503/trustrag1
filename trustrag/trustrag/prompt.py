NO_INFO = "Tôi không tìm thấy thông tin này trong tài liệu."


def build_prompt(question: str, chunks: list[dict]) -> str:
    # Ghép câu hỏi và các đoạn truy xuất thành một chuỗi gửi cho mô hình. Đánh số nguồn từ 1 để trích dẫn.
    ctx = "\n".join(f"[{i + 1}] ({c['doc']}) {c['text']}" for i, c in enumerate(chunks))
    return f"""Bạn là trợ lý nội bộ. CHỈ trả lời dựa trên TÀI LIỆU bên dưới.
Nếu tài liệu không có thông tin, trả lời đúng câu: "{NO_INFO}"
Trích dẫn nguồn bằng số trong ngoặc vuông, ví dụ [1].

TÀI LIỆU:
{ctx}

CÂU HỎI: {question}
TRẢ LỜI:"""
