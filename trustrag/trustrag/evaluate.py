import json
from pathlib import Path

import numpy as np

from .prompt import NO_INFO
from .rerank import RERANK_CANDIDATES


def load_jsonl(path) -> list[dict]:
    # JSONL chứa một đối tượng JSON mỗi dòng. Đọc UTF-8, bỏ dòng trống rồi đổi mỗi dòng thành dict.
    return [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]


def _norm(s: str) -> str:
    # Đổi sang chữ thường và gộp khoảng trắng để so hai chuỗi ổn định hơn.
    return " ".join(s.lower().split())


def _evidence_rank(evidence: str, chunks) -> int | None:
    # next(..., None) lấy hạng đầu tiên chứa bằng chứng, hoặc None nếu đã duyệt hết mà chưa thấy.
    expected = _norm(evidence)
    return next((rank for rank, chunk in enumerate(chunks, 1) if expected in _norm(chunk["text"])), None)


def eval_retrieval(rag, golden_path, ks=(1, 3, 5), show_misses: bool = False, *, split: str | None = None) -> dict:
    """Đo recall@k và MRR. Một câu hỏi 'trúng' ở hạng r nếu chunk hạng r là chunk đầu tiên chứa bằng chứng.

    Quy tắc: chỉnh tham số (chunk, k, ...) bằng tập dev; chỉ báo cáo tập test ở bước cuối.
    """
    rows = load_jsonl(golden_path)
    # Truy xuất đến k lớn nhất một lần cho mỗi câu, rồi dùng cùng kết quả để đo các k nhỏ hơn.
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
            # True/False được tính như 1/0 khi lấy trung bình. MRR lấy 1/hạng, câu trượt tính 0.
            res = {f"recall@{k}": float(np.mean([(x is not None and x <= k) for x in ranks])) for k in ks}
            res["MRR"] = float(np.mean([0.0 if x is None else 1.0 / x for x in ranks]))
            res["n"] = len(sub)
            results[current_split] = res
            if show_misses and (split is not None or current_split == "dev"):
                res["misses"] = misses
    finally:
        # Khôi phục k cho lần dùng rag tiếp theo, kể cả khi vòng lặp đánh giá gặp lỗi.
        rag.k = old_k
    return results


def eval_answers(rag, golden_path, split: str = "dev", *, ids=None) -> dict:
    """Thu đầu ra để chấm tay và đếm hành vi từ chối theo nhãn dữ liệu."""
    # Chạy hỏi đáp thật trên split đã chọn. Kèm đáp án mẫu và đoạn truy xuất cho người đọc chấm nội dung.
    cases = []
    for row in load_jsonl(golden_path):
        # Lọc trước khi gọi RAG để tiết kiệm thời gian sinh câu trên CPU.
        if row["split"] != split or (ids is not None and row["id"] not in ids):
            continue
        answerable = row.get("answerable", True)
        result = rag.ask(row["question"], include_context=True)
        # pop() lấy giá trị ra đồng thời xóa khóa context. Báo cáo đặt lại tên thành retrieved_chunks.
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

    # Đếm riêng tình huống có đáp án và thiếu bằng chứng để phân biệt hai kiểu lỗi khi từ chối.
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


def eval_rerank(rag, reranker, golden_path, split: str = "dev") -> dict:
    # Với mỗi câu có đáp án, lấy top 5 đúng một lần. Hai lượt chấm dùng chung danh sách ứng viên.
    cases = []
    for row in load_jsonl(golden_path):
        if row["split"] != split or not row.get("answerable", True):
            continue
        before = rag.retrieve(row["question"], limit=RERANK_CANDIDATES)
        after = reranker.rerank(row["question"], before)
        cases.append({
            "id": row["id"],
            "question": row["question"],
            "before_rank": _evidence_rank(row["evidence"], (chunk for chunk, _ in before)),
            "after_rank": _evidence_rank(row["evidence"], (chunk for chunk, _ in after)),
            "before_chunks": [chunk["id"] for chunk, _ in before],
            "after_chunks": [chunk["id"] for chunk, _ in after],
        })
    # Recall@1 là số câu có bằng chứng ngay hạng 1 chia cho số câu có đáp án.
    return {
        "n": len(cases),
        "before_hits": sum(case["before_rank"] == 1 for case in cases),
        "after_hits": sum(case["after_rank"] == 1 for case in cases),
        "cases": cases,
    }


def eval_cache(embedder, pairs_path, c_fp: float = 9.0, c_fn: float = 1.0, thresholds=None) -> dict:
    """Quét ngưỡng cosine cho cache. Dương tính = 'cùng ý, trả lại đáp án cũ'.

    FP (trả nhầm đáp án) thường đắt hơn FN (bỏ lỡ cơ hội tiết kiệm) nên chọn ngưỡng theo tổng chi phí.
    """
    pairs = load_jsonl(pairs_path)
    a = embedder.encode([p["a"] for p in pairs])
    b = embedder.encode([p["b"] for p in pairs])
    # Hai ma trận có các câu tương ứng theo hàng. Nhân từng cột rồi cộng theo hàng để cho một điểm mỗi cặp.
    sims = np.sum(a * b, axis=1)
    y = np.array([p["same"] for p in pairs])
    if thresholds is None:
        thresholds = np.round(np.arange(0.30, 1.0, 0.05), 2)
    rows = []
    for t in thresholds:
        pred = sims >= t
        # pred là quyết định dùng cache. y là nhãn đúng (1 = cùng ý). & ghép hai điều kiện theo từng cặp.
        tp = int(np.sum(pred & (y == 1)))
        fp = int(np.sum(pred & (y == 0)))
        fn = int(np.sum(~pred & (y == 1)))
        tn = int(np.sum(~pred & (y == 0)))
        prec = tp / (tp + fp) if tp + fp else float("nan")
        rec = tp / (tp + fn) if tp + fn else float("nan")
        rows.append({"threshold": float(t), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
                     "precision": prec, "recall": rec, "cost": fp * c_fp + fn * c_fn})
    # lambda lấy khóa sắp xếp cho mỗi dòng. Cùng chi phí thì chọn ngưỡng cao hơn.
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
    # Lưu điểm đoạn hạng 1 cùng nhãn của câu hỏi để thử nhiều ngưỡng mà chỉ truy xuất mỗi câu một lần.
    top = []
    for r in rows:
        hits = rag.retrieve(r["question"])
        top.append((r.get("answerable", True), hits[0][1]))
    scores = [s for _, s in top]
    out = []
    # linspace tạo steps mức cách đều. Với từng mức, giả lập trả lời hoặc từ chối dựa trên điểm.
    for t in np.round(np.linspace(min(scores), max(scores), steps), 3):
        ans = [s >= t for ok, s in top if ok]
        non = [s < t for ok, s in top if not ok]
        out.append({"min_score": float(t),
                    "answered": float(np.mean(ans)) if ans else float("nan"),
                    "abstained": float(np.mean(non)) if non else float("nan")})
    return out
