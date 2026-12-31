"""Đo riêng ba thay đổi VLM trên Dev bằng hai lượt suy luận và nhiều lần xếp lại."""
import argparse
import json
from pathlib import Path
from statistics import mean

from .visual.fusion import rank_vlm
from .visual_compare import render_comparison
from .visual_eval import _sha256, load_queries

FOLDER = Path("store/visual-reports")
DATASET = Path("data/visual/eval/queries-dev.jsonl")
PIXELS = (65536, 131072)
WEIGHTS = (0, 0.25, 0.5, 0.75, 1)
THRESHOLDS = (None, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50)
K = 5


def candidates(report, queries, digest, pixels, crop=False):
    """Chỉ phát lại khi đủ toàn bộ Top-10 trước lọc, đúng query và phiên bản nhãn."""
    expected = dict(split="dev", dataset_sha256=digest, k=10, vlm_candidates=10,
                    granularity="image", rerank=crop, verify_shirt_color=crop,
                    ranking_method="qwen3_vl", score_threshold=0.22, vlm_min_score=None)
    if crop:
        expected["rerank_weight"] = 0.75
    # Phiên bản đầu dùng cố định 65.536 pixel và chỉ xếp theo Qwen.
    if (any(report[key] != value for key, value in expected.items())
            or report.get("vlm_max_pixels", 65536) != pixels
            or report.get("vlm_weight", 1) != 1):
        raise ValueError("Cần báo cáo Qwen gốc, chưa trộn điểm hay lọc VLM, cùng bộ Dev.")
    rows = {row["query_id"]: row for row in report["per_query"]}
    if len(rows) != len(queries) or len(rows) != len(report["per_query"]):
        raise ValueError("Thiếu hoặc trùng truy vấn.")
    if sum(row["vlm_scored"] for row in rows.values()) != report["vlm_scored"]:
        raise ValueError("Tổng số điểm Qwen không khớp.")
    pools = {}
    for query in queries:
        key = query["query_id"]
        row = rows[key]
        hits = sorted(row["top_results"], key=lambda h: h["retrieval_rank"])
        ids = {h["asset_id"] for h in hits}
        if (row["query"] != query["query"] or row["split"] != query["split"]
                or len(ids) != len(hits) or len(hits) != row["vlm_scored"]
                or len(hits) > 10 or not ids <= set(query["judged_asset_ids"])
                or any(h["retrieval_rank"] != i for i, h in enumerate(hits, 1))):
            raise ValueError(f"{key} thiếu điểm hoặc sai danh sách ảnh.")
        pools[key] = hits
    return pools


def replay(queries, pools, pixels, weight, threshold):
    """Xếp hạng bằng đúng hàm của API. Chỉ mở nhãn sau khi đã chọn Top-5."""
    rows, positives, rejected = [], [], []
    for query in queries:
        key = query["query_id"]
        hits = pools[key]
        ranked = rank_vlm([h["retrieval_score"] for h in hits],
                          [h["vlm_score"] for h in hits], weight, threshold)
        top = [{**hits[i], "score": score} for i, score in ranked[:K]]
        if weight == 0 and threshold is None:
            # Dòng đối chứng chỉ dùng CLIP. Không hiện điểm Qwen hay mũi tên đổi hạng.
            for hit in top:
                for field in ("vlm_score", "retrieval_rank", "retrieval_score"):
                    hit.pop(field, None)
        row = dict(query_id=key, top_results=top, returned_count=len(top))
        rows.append(row)
        relevant = set(query["relevant_asset_ids"])
        if query["split"] == "dev_no_relevant":
            rejected.append(not top)
            row["no_relevant_correct"] = not top
            continue
        # Tương tự visual_eval, mẫu số precision luôn là K, kể cả khi trả ít hơn.
        ranks = [r for r, hit in enumerate(top, 1) if hit["asset_id"] in relevant]
        row.update(relevant_count=len(relevant), relevant_found_at_k=len(ranks),
                   recall_at_k=len(ranks) / len(relevant), precision_at_k=len(ranks) / K,
                   reciprocal_rank=1 / ranks[0] if ranks else 0)
        positives.append(row)
    if not positives or not rejected:
        raise ValueError("Cần đủ cả hai nhóm truy vấn Dev.")
    return dict(vlm_max_pixels=pixels, vlm_weight=weight, vlm_min_score=threshold,
                mean_recall_at_k=mean(r["recall_at_k"] for r in positives),
                mean_precision_at_k=mean(r["precision_at_k"] for r in positives),
                mrr=mean(r["reciprocal_rank"] for r in positives),
                no_relevant_correct_rate=mean(rejected),
                empty_positive=sum(not r["top_results"] for r in positives), per_query=rows)


def select_run(runs):
    """Ưu tiên Recall trong nhóm trả rỗng đúng và không bỏ trắng câu có ảnh đúng."""
    valid = [r for r in runs if r["no_relevant_correct_rate"] == 1 and not r["empty_positive"]]
    return max(valid, key=lambda r: (r["mean_recall_at_k"], r["mean_precision_at_k"],
                                     r["mrr"], -r["vlm_max_pixels"]), default=None)


def main():
    """Lưu toàn bộ bảng điểm, cùng hình ảnh đối chiếu của các phương án chính."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-crop", action="store_true", help="Đối chiếu thêm crop + lọc màu ở 131.072 pixel")
    args = parser.parse_args()
    assets = {a["asset_id"]: a for a in map(json.loads, Path("data/visual/manifest.jsonl").read_text("utf-8").splitlines())}
    queries = load_queries(DATASET, set(assets))
    if any(q["split"] not in {"dev", "dev_no_relevant"} for q in queries):
        raise ValueError("Không dùng nhãn Evaluation để chọn tham số.")
    digest = _sha256(DATASET)
    runs, sources = {}, []
    reference = None
    for pixels in PIXELS:
        path = FOLDER / f"vlm-pool-{pixels}.json"
        report = json.loads(path.read_text("utf-8"))
        pools = candidates(report, queries, digest, pixels)
        # Khác danh sách hoặc điểm CLIP thì không thể quy thay đổi cho độ phân giải.
        signature = (report["model_ids"], report["vlm_model"],
                     {key: [(h["asset_id"], round(h["retrieval_score"], 6)) for h in hits]
                      for key, hits in pools.items()})
        if reference is not None and signature != reference:
            raise ValueError("Hai lượt đo khác model, ảnh ứng viên hoặc điểm CLIP.")
        reference = signature
        sources.append(dict(file=path.name, sha256=_sha256(path), **{key: report[key] for key in
                            ("created_at_utc", "vlm_model", "model_ids", "latency_mean_ms", "vlm_scored")}))
        for weight in WEIGHTS:
            for threshold in THRESHOLDS:
                runs[pixels, weight, threshold] = replay(queries, pools, pixels, weight, threshold)

    selected = select_run(runs.values())
    examples = [
        ("CLIP toàn ảnh", runs[65536, 0, None]),
        ("Qwen gốc · 65.536 pixel", runs[65536, 1, None]),
        ("1. Qwen · 131.072 pixel", runs[131072, 1, None]),
        ("2. Trộn 50% Qwen · 65.536 pixel", runs[65536, 0.5, None]),
        ("3. Ngưỡng Qwen 0,30 · 65.536 pixel", runs[65536, 1, 0.30]),
        ("Kết hợp cả ba · 131.072 pixel · 50% Qwen · ngưỡng 0,30", runs[131072, 0.5, 0.30]),
        ("Kết hợp cả ba · 131.072 pixel · 50% Qwen · ngưỡng 0,35", runs[131072, 0.5, 0.35]),
    ]
    if selected:
        examples.append((f'Chọn trên Dev · {selected["vlm_max_pixels"]} pixel · '
                         f'{selected["vlm_weight"]:.0%} Qwen · ngưỡng {selected["vlm_min_score"]}', selected))
    # Khi thêm crop, tập ứng viên có thể đổi. Giữ riêng, không đưa vào lưới trên.
    crop_runs = []
    if args.include_crop:
        path = FOLDER / "vlm-crop-pool-131072.json"
        report = json.loads(path.read_text("utf-8"))
        pools = candidates(report, queries, digest, 131072, crop=True)
        if (report["model_ids"], report["vlm_model"]) != reference[:2]:
            raise ValueError("Báo cáo crop khác model.")
        sources.append(dict(file=path.name, sha256=_sha256(path), **{key: report[key] for key in
                            ("created_at_utc", "vlm_model", "model_ids", "latency_mean_ms",
                             "vlm_scored", "person_collection")}))
        crop_runs = [replay(queries, pools, 131072, w, None) for w in WEIGHTS]
        for title, weight, threshold in [
            ("Crop + màu", 0, None),
            ("Crop + màu + Qwen 131.072", 1, None),
            ("Crop + màu + Qwen 131.072 · ngưỡng 0,35", 1, 0.35),
            ("Crop + màu + 50% Qwen 131.072 · ngưỡng 0,35", 0.5, 0.35),
        ]:
            examples.append((title, replay(queries, pools, 131072, weight, threshold)))
    # Chỉ lưu chi tiết từng ảnh cho các cấu hình chính. Có thể tính lại từ hai file gốc.
    summary = [{k: v for k, v in row.items() if k != "per_query"} for row in runs.values()]
    output = dict(dataset_sha256=digest, k=K, sources=sources, grid=summary,
                  comparisons=dict(examples), selected=selected, crop_weight_sweep=crop_runs)
    (FOLDER / "vlm-experiments.json").write_text(json.dumps(output, ensure_ascii=False, indent=2), "utf-8")
    render_comparison(queries, assets, examples, FOLDER / "vlm-experiments.html")
    for name, run in examples:
        print(f'{name} | R {run["mean_recall_at_k"]:.2%} | P {run["mean_precision_at_k"]:.2%} '
              f'| MRR {run["mrr"]:.4f} | Trả rỗng đúng {run["no_relevant_correct_rate"]:.0%} '
              f'| Trả rỗng nhầm {run["empty_positive"]}')


if __name__ == "__main__":
    main()
