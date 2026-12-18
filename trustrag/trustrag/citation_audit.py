"""Buổi 8. Đánh dấu từng câu cần xem lại, không tự sửa câu trả lời."""

import re

from .chunking import split_sentences
from .prompt import NO_INFO


REF = re.compile(r"\[([0-9]+)\]")


def split_claims(text):
    """Tạm coi mỗi câu là một kết luận. Giữ dấu chấm bên trong 1.200.000."""
    # Gắn nguồn cuối câu kiểu '... đồng. [1] [2]' vào câu phía trước.
    text = re.sub(r"([.!?])\s+(\[\d+\](?:[ \t]*\[\d+\])*)(?=\s|$)",
                  lambda m: " " + m[2].strip() + m[1], text.strip())
    for sentence in split_sentences(text):
        # dict.fromkeys bỏ số nguồn trùng trong cùng câu và giữ thứ tự xuất hiện.
        refs = list(dict.fromkeys(int(n) for n in REF.findall(sentence)))
        claim = REF.sub("", sentence).strip().rstrip(".!?").strip()
        yield claim, refs


def audit_answer(text, chunks, verifier, threshold=0.8):
    """Mỗi cặp (đoạn được dẫn, câu khẳng định) được chấm độc lập."""
    if not 0 <= threshold <= 1:
        raise ValueError("Ngưỡng phải từ 0 đến 1.")
    if text.strip() == NO_INFO:
        return {"status": "refusal", "claims": []}

    claims = []
    for claim, refs in split_claims(text):
        checks = []
        for ref in refs:
            # [1] là chunks[0]. Chặn [0] trước khi Python vô tình đọc chunks[-1].
            if not 1 <= ref <= len(chunks):
                checks.append({"ref": ref, "status": "invalid_reference"})
                continue
            source = chunks[ref - 1]
            check = {"ref": ref, "id": source["id"], "premise": source["text"]}
            if not claim or not source["text"].strip():
                check["status"] = "empty_input"
            else:
                # P là chính chunk được dẫn. H không chứa ký hiệu [1] hoặc [2].
                result = verifier.verify(source["text"], claim, threshold)
                check.update(label=result.label, scores=result.scores,
                             status="supported" if result.supported else "weak_support")
            checks.append(check)

        # Một nguồn đúng không che được một nguồn sai. Vẫn giữ điểm từng nguồn để đọc.
        if not checks:
            status = "missing_citation"
        elif all(check["status"] == "supported" for check in checks):
            status = "supported"
        else:
            status = "review"
        claims.append({"claim": claim, "status": status, "checks": checks})
    passed = bool(claims) and all(c["status"] == "supported" for c in claims)
    return {"status": "supported" if passed else "review", "claims": claims}
