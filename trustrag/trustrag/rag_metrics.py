"""Buổi 9. Chấm theo câu hỏi, theo kết luận và theo cặp kết luận–nguồn."""

from math import ceil
from statistics import median

from .citation_audit import audit_answer
from .evaluate import _evidence_rank


def ratio(n, total):
    """Không có mẫu thì để null. Điểm 0 có nghĩa là đã đo nhưng không đạt."""
    return {"count": n, "total": total, "value": n / total if total else None}


def score_case(case, verifier=None, threshold=0.8, grade=None):
    """Đo từng ca. Không đưa đáp án mẫu vào NLI."""
    chunks = case["retrieved_chunks"]
    answered = not case["abstained"]
    # TP nghĩa là trả lời câu có đáp án, chưa đảm bảo nội dung đúng.
    if case["answerable"]:
        decision = "TP" if answered else "FN"
        rank = _evidence_rank(case["evidence"], chunks)
    else:
        decision = "FP" if answered else "TN"
        rank = None
    row = dict(id=case["id"], question=case["question"], answer=case["answer"],
               expected_answer=case["expected_answer"], decision=decision, rank=rank,
               latency_ms=case["latency_ms"], grade=grade, claims=[])
    if not answered or verifier is None:
        return row

    # Báo cáo cũ có thể trả nguồn [1] từ hạng 2 sau khi lọc luật. Ánh xạ bằng ID.
    by_id = {c["id"]: c for c in chunks}
    sources = [by_id[s["id"]] for s in case["sources"]]
    audit = audit_answer(case["answer"], sources, verifier, threshold)
    for claim in audit["claims"]:
        # Faithfulness xét cả ngữ cảnh. Tận dụng điểm NLI buổi 8 của các nguồn đã dẫn.
        checked = {c["id"]: c for c in claim["checks"] if "id" in c}
        support = next((key for key, c in checked.items() if c["status"] == "supported"), None)
        if support is None and claim["claim"]:
            for chunk in chunks:
                if chunk["id"] not in checked:
                    result = verifier.verify(chunk["text"], claim["claim"], threshold)
                    if result.supported:
                        support = chunk["id"]
                        break
        claim["supporting_chunk"] = support
        row["claims"].append(claim)
    return row


def summarize(rows, k, with_nli):
    """Mỗi chỉ số có mẫu số riêng. Chỉ tính retrieval trên câu có bằng chứng chuẩn."""
    counts = {key: sum(r["decision"] == key for r in rows) for key in ("TP", "FP", "FN", "TN")}
    tp, fp, fn, tn = (counts[key] for key in ("TP", "FP", "FN", "TN"))
    ranks = [r["rank"] for r in rows if r["decision"] in ("TP", "FN")]
    metrics = {}
    for limit in sorted({1, min(3, k), k}):
        hits = sum(rank is not None and rank <= limit for rank in ranks)
        metrics[f"recall@{limit}"] = ratio(hits, len(ranks))
    metrics["MRR"] = ratio(sum(1 / rank for rank in ranks if rank), len(ranks))
    metrics["answer_precision"] = ratio(tp, tp + fp)
    metrics["answer_recall"] = ratio(tp, tp + fn)
    metrics["answer_F1"] = ratio(2 * tp, 2 * tp + fp + fn)
    metrics["correct_refusal"] = ratio(tn, tn + fp)

    # Chỉ dùng đánh giá thủ công khớp câu hỏi, đáp án chuẩn và câu trả lời hiện tại.
    reviewed = [r["grade"] for r in rows if r["grade"] is not None]
    metrics["review_coverage"] = ratio(len(reviewed), tp + fp)
    for name in ("relevant", "correct"):
        metrics[name] = ratio(sum(g[name] for g in reviewed), len(reviewed))
    if len(reviewed) == tp + fp:
        # Từ chối đúng được một điểm. Câu cần trả lời phải vừa đúng vừa sát câu hỏi.
        passed = sum(r["decision"] == "TP" and r["grade"]["relevant"] and r["grade"]["correct"] for r in rows)
        metrics["end_to_end"] = ratio(passed + tn, len(rows))
    if with_nli:
        claims = [c for r in rows for c in r["claims"]]
        pairs = [p for c in claims for p in c["checks"]]
        metrics["faithfulness_nli"] = ratio(sum(c["supporting_chunk"] is not None for c in claims), len(claims))
        metrics["citation_coverage"] = ratio(sum(any("id" in p for p in c["checks"]) for c in claims), len(claims))
        metrics["citation_precision_nli"] = ratio(sum(p["status"] == "supported" for p in pairs), len(pairs))
    times = sorted(r["latency_ms"] for r in rows)
    return {"counts": counts, "metrics": metrics, "median_ms": median(times),
            "p95_ms": times[ceil(0.95 * len(times)) - 1]}
