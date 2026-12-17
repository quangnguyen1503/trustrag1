import re

# Regex là mẫu tìm trong chuỗi. Ở đây ta tách tại khoảng trắng sau dấu câu hoặc tại chỗ xuống dòng.
_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_MD_PREFIX = re.compile(r"^\s*(#+|[-*])\s*")


def clean_markdown(text: str) -> str:
    """Bỏ ký hiệu đầu dòng của markdown (#, -, *) để chunk sạch hơn."""
    # splitlines() cho từng dòng. Biểu thức [...] tạo danh sách các dòng đã bỏ ký hiệu.
    lines = [_MD_PREFIX.sub("", ln) for ln in text.splitlines()]
    return "\n".join(lines)


def split_sentences(text: str) -> list[str]:
    # Trả danh sách câu hoặc dòng. strip() bỏ khoảng trắng ở hai đầu và điều kiện if lọc mục rỗng.
    return [s.strip() for s in _SPLIT.split(text) if s.strip()]


def chunk_text(text: str, max_chars: int = 500, overlap_sents: int = 1) -> list[str]:
    """Gom các câu thành chunk có độ dài <= max_chars (trừ khi một câu đã dài hơn).

    Chunk sau lặp lại `overlap_sents` câu cuối của chunk trước để ý không bị cắt đứt.
    """
    # max_chars là ngưỡng dùng để quyết định khi nào chốt đoạn. Câu được giữ nguyên nên đoạn có thể dài hơn ngưỡng.
    sents = split_sentences(text)
    chunks: list[str] = []
    cur: list[str] = []  # Các câu đang gom cho đoạn hiện tại.
    for s in sents:
        # Tính thử độ dài khi nối câu mới. Mỗi dấu cách giữa hai câu chiếm một ký tự.
        if cur and sum(len(x) + 1 for x in cur) + len(s) > max_chars:
            chunks.append(" ".join(cur))
            # Lát cắt [-n:] lấy n câu cuối của đoạn vừa chốt để mở đầu đoạn kế tiếp.
            cur = cur[-overlap_sents:] if overlap_sents > 0 else []
        cur.append(s)
    if cur:  # Vòng lặp kết thúc vẫn có thể còn một đoạn chưa đưa vào kết quả.
        chunks.append(" ".join(cur))
    return chunks
