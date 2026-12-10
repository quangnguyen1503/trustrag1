import json
from pathlib import Path

import numpy as np

from .prompt import NO_INFO


def load_jsonl(path) -> list[dict]:
    return [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def _evidence_rank(evidence: str, chunks) -> int | None:
    expected = _norm(evidence)
    return next((rank for rank, chunk in enumerate(chunks, 1) if expected in _norm(chunk["text"])), None)


def eval_retrieval(rag, golden_path, ks=(1, 3, 5), show_misses: bool = False, *, split: str | None = None) -> dict:
    """Đo recall@k và MRR. Một câu hỏi 'trúng' ở hạng r nếu chunk hạng r là chunk đầu tiên chứa bằng chứng.

    Quy tắc: chỉnh tham số (chunk, k, ...) bằng tập dev; chỉ báo cáo tập test ở bước cuối.
    """
    rows = load_jsonl(golden_path)
    old_k, rag.k = rag.k, max(ks)
    results = {}
    try:
        for current_split in ("dev", "test") if split is None else (split,):
            sub = [r for r in rows if r["split"] == current_split and r.get("answerable", True)]
            if not sub:
                continue
            ranks, misses = [], []
            for r in sub:
                hits = rag.retrieve(r["question"])
                rank = _evidence_rank(r["evidence"], (chunk for chunk, _ in hits))
                ranks.append(rank)
                if rank is None or rank > 1:
                    top_id = hits[0][0]["id"] if hits else None
                    misses.append((r["id"], r["question"], rank, top_id))
            res = {f"recall@{k}": float(np.mean([(x is not None and x <= k) for x in ranks])) for k in ks}
            res["MRR"] = float(np.mean([0.0 if x is None else 1.0 / x for x in ranks]))
            res["n"] = len(sub)
            results[current_split] = res
            if show_misses and (split is not None or current_split == "dev"):
                res["misses"] = misses
    finally:
        rag.k = old_k
    return results


def eval_answers(rag, golden_path, split: str = "dev") -> dict:
    """Thu đầu ra để chấm tay và đếm hành vi từ chối theo nhãn dữ liệu."""
    cases = []
    for row in load_jsonl(golden_path):
        if row["split"] != split:
            continue
        answerable = row.get("answerable", True)
        result = rag.ask(row["question"], include_context=True)
        context = result.pop("context")
        cases.append({
            "id": row["id"],
            "question": row["question"],
            "answerable": answerable,
            "expected_answer": row.get("expected_answer") if answerable else NO_INFO,
            "evidence": row.get("evidence"),
            "evidence_rank": _evidence_rank(row["evidence"], context) if answerable else None,
            "abstained": result["answer"] == NO_INFO,
            "retrieved_chunks": context,
            **result,
        })

    answerable_cases = [case for case in cases if case["answerable"]]
    unanswerable_cases = [case for case in cases if not case["answerable"]]
    return {
        "split": split,
        "summary": {
            "total": len(cases),
            "answerable": len(answerable_cases),
            "unanswerable": len(unanswerable_cases),
            "retrieved_evidence": sum(case["evidence_rank"] is not None for case in answerable_cases),
            "answered_answerable": sum(not case["abstained"] for case in answerable_cases),
            "abstained_unanswerable": sum(case["abstained"] for case in unanswerable_cases),
        },
        "cases": cases,
    }


def eval_cache(embedder, pairs_path, c_fp: float = 9.0, c_fn: float = 1.0, thresholds=None) -> dict:
    """Quét ngưỡng cosine cho cache. Dương tính = 'cùng ý, trả lại đáp án cũ'.

    FP (trả nhầm đáp án) thường đắt hơn FN (bỏ lỡ cơ hội tiết kiệm) nên chọn ngưỡng theo tổng chi phí.
    """
    pairs = load_jsonl(pairs_path)
    a = embedder.encode([p["a"] for p in pairs])
    b = embedder.encode([p["b"] for p in pairs])
    sims = np.sum(a * b, axis=1)
    y = np.array([p["same"] for p in pairs])
    if thresholds is None:
        thresholds = np.round(np.arange(0.30, 1.0, 0.05), 2)
    rows = []
    for t in thresholds:
        pred = sims >= t
        tp = int(np.sum(pred & (y == 1)))
        fp = int(np.sum(pred & (y == 0)))
        fn = int(np.sum(~pred & (y == 1)))
        tn = int(np.sum(~pred & (y == 0)))
        prec = tp / (tp + fp) if tp + fp else float("nan")
        rec = tp / (tp + fn) if tp + fn else float("nan")
        rows.append({"threshold": float(t), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
                     "precision": prec, "recall": rec, "cost": fp * c_fp + fn * c_fn})
    best = min(rows, key=lambda r: (r["cost"], -r["threshold"]))
    return {"rows": rows, "best": best, "sims_same": sims[y == 1].tolist(), "sims_diff": sims[y == 0].tolist()}


def eval_abstain(rag, golden_path, split: str | None = None, steps: int = 11) -> list[dict]:
    """Đo khả năng 'từ chối đúng lúc': quét ngưỡng min_score trên điểm cosine của chunk hạng 1.

    - answered: tỉ lệ câu CÓ đáp án vẫn được trả lời (càng cao càng tốt).
    - abstained: tỉ lệ câu KHÔNG có đáp án bị từ chối (càng cao càng tốt).
    Chỉ đo việc từ chối, chưa đo câu trả lời đúng hay sai.
    """
    rows = load_jsonl(golden_path)
    if split:
        rows = [r for r in rows if r["split"] == split]
    top = []
    for r in rows:
        hits = rag.retrieve(r["question"])
        top.append((r.get("answerable", True), hits[0][1]))
    scores = [s for _, s in top]
    out = []
    for t in np.round(np.linspace(min(scores), max(scores), steps), 3):
        ans = [s >= t for ok, s in top if ok]
        non = [s < t for ok, s in top if not ok]
        out.append({"min_score": float(t),
                    "answered": float(np.mean(ans)) if ans else float("nan"),
                    "abstained": float(np.mean(non)) if non else float("nan")})
    return out
