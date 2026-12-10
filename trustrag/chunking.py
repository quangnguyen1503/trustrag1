import re

_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_MD_PREFIX = re.compile(r"^\s*(#+|[-*])\s*")


def clean_markdown(text: str) -> str:
    """Bỏ ký hiệu đầu dòng của markdown (#, -, *) để chunk sạch hơn."""
    lines = [_MD_PREFIX.sub("", ln) for ln in text.splitlines()]
    return "\n".join(lines)


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SPLIT.split(text) if s.strip()]


def chunk_text(text: str, max_chars: int = 500, overlap_sents: int = 1) -> list[str]:
    """Gom các câu thành chunk có độ dài <= max_chars (trừ khi một câu đã dài hơn).

    Chunk sau lặp lại `overlap_sents` câu cuối của chunk trước để ý không bị cắt đứt.
    """
    sents = split_sentences(text)
    chunks: list[str] = []
    cur: list[str] = []
    for s in sents:
        if cur and sum(len(x) + 1 for x in cur) + len(s) > max_chars:
            chunks.append(" ".join(cur))
            cur = cur[-overlap_sents:] if overlap_sents > 0 else []
        cur.append(s)
    if cur:
        chunks.append(" ".join(cur))
    return chunks
