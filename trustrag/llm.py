import os


def llm_available() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


def generate(prompt: str) -> str:
    """Gọi LLM. Mặc định dùng Anthropic API; đổi sang nhà cung cấp khác bằng cách sửa hàm này.

    Đặt LLM_MODEL để chọn mô hình khác. Kiểm tra tên mô hình hiện hành trong tài liệu của nhà cung cấp.
    """
    import anthropic

    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=os.getenv("LLM_MODEL", "claude-sonnet-5-5"),
        max_tokens=500,
        messages=[{"role": "user", "content": prompt}],
    )
    return msg.content[0].text.strip()
