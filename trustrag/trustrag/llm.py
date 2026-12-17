import os


def llm_available() -> bool:
    # Kiểm tra biến môi trường chứa khóa có giá trị hay không. Đây là kiểm tra cấu hình tại máy.
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def generate(prompt: str) -> str:
    """Gọi LLM. Mặc định dùng Anthropic API; đổi sang nhà cung cấp khác bằng cách sửa hàm này.

    Đặt LLM_MODEL để chọn mô hình khác. Kiểm tra tên mô hình hiện hành trong tài liệu của nhà cung cấp.
    """
    # Import tại đây để chế độ trích đoạn vẫn chạy được khi chưa cài thư viện Anthropic.
    import anthropic

    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=os.getenv("LLM_MODEL", "claude-sonnet-5-5"),
        max_tokens=500,
        messages=[{"role": "user", "content": prompt}],
    )
    return msg.content[0].text.strip()  # Lấy văn bản từ khối nội dung đầu tiên và bỏ dấu cách thừa.
