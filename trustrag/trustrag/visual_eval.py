"""Đánh giá Text-to-Image Retrieval qua đúng HTTP API mà UI sử dụng.

Dataset JSONL lưu từng query cùng image IDs đã được người gán nhãn kiểm tra.
Evaluator giữ riêng development, evaluation và no-relevant queries để tránh
dùng bộ kiểm tra cuối cùng cho việc tinh chỉnh.
"""
import argparse
import asyncio
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from time import perf_counter

VALID_SPLITS = {"dev", "dev_no_relevant", "evaluation", "no_relevant"}


def load_queries(path, expected_asset_ids=None):
    """Đọc query JSONL và xác nhận Ground Truth trước khi gọi API.

    Mỗi dòng là một query. `judged_asset_ids` ghi các ảnh đã xem xét;
    `relevant_asset_ids` là positive labels; `unknown_asset_ids` bị loại khỏi
    positive/negative. Nếu biết corpus IDs, yêu cầu judged IDs bằng toàn corpus.
    """
    rows = []
    query_ids = set()
    for line_number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"JSON lỗi ở dòng {line_number}: {exc}") from exc

        # Dùng set để báo một lần toàn bộ field bắt buộc còn thiếu.
        required = {"query_id", "split", "query", "relevant_asset_ids", "judged_asset_ids"}
        missing = required - row.keys()
        if missing:
            raise ValueError(f"Dòng {line_number} thiếu trường: {', '.join(sorted(missing))}")
        if row["split"] not in VALID_SPLITS:
            raise ValueError(f"Dòng {line_number}: split phải là một trong {sorted(VALID_SPLITS)}")
        if row.get("granularity", "image") not in {"image", "person", "hybrid"}:
            raise ValueError(f"Dòng {line_number}: granularity phải là image, person hoặc hybrid")
        if row["query_id"] in query_ids:
            raise ValueError(f"Dòng {line_number}: query_id bị trùng: {row['query_id']}")
        query_ids.add(row["query_id"])
        if not isinstance(row["relevant_asset_ids"], list):
            raise ValueError(f"Dòng {line_number}: relevant_asset_ids phải là danh sách")
        if not isinstance(row["judged_asset_ids"], list):
            raise ValueError(f"Dòng {line_number}: judged_asset_ids phải là danh sách")
        # Chuẩn hóa ID thành string để so sánh ổn định với Qdrant payload.
        judged = set(map(str, row["judged_asset_ids"]))
        relevant = set(map(str, row["relevant_asset_ids"]))
        if expected_asset_ids is not None and judged != expected_asset_ids:
            raise ValueError(f"Dòng {line_number}: Ground Truth chưa bao phủ đúng toàn bộ corpus manifest")
        if not relevant.issubset(judged):
            raise ValueError(f"Dòng {line_number}: relevant_asset_ids phải nằm trong judged_asset_ids")
        unknown = row.get("unknown_asset_ids", [])
        if not isinstance(unknown, list):
            raise ValueError(f"Dòng {line_number}: unknown_asset_ids phải là danh sách")
        if set(row["relevant_asset_ids"]) & set(unknown):
            raise ValueError(f"Dòng {line_number}: một ảnh không thể vừa relevant vừa unknown")
        if not set(map(str, unknown)).issubset(judged):
            raise ValueError(f"Dòng {line_number}: unknown_asset_ids phải nằm trong judged_asset_ids")
        is_no_relevant = row["split"] in {"dev_no_relevant", "no_relevant"}
        if is_no_relevant and row["relevant_asset_ids"]:
            raise ValueError(f"Dòng {line_number}: query no-relevant phải có relevant_asset_ids rỗng")
        if is_no_relevant and unknown:
            raise ValueError(f"Dòng {line_number}: query no-relevant cần được gán nhãn đầy đủ, không còn ảnh unknown")
        if not is_no_relevant and not row["relevant_asset_ids"]:
            raise ValueError(f"Dòng {line_number}: query dev/evaluation cần ít nhất một ảnh relevant")
        rows.append(row)

    if not rows:
        raise ValueError("Evaluation dataset không có query nào.")
    return rows


def load_person_counts(path):
    """Đọc corpus manifest và trả mapping asset_id -> person_count.

    Ngoài số người, yêu cầu path/source/license/attribution để manifest có đủ
    thông tin index và truy nguồn ảnh công khai. Manifest lỗi sẽ dừng sớm.
    """
    if not path:
        return None
    counts = {}
    for line_number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        asset_id = row.get("asset_id")
        required_provenance = ("path", "source_url", "license", "attribution")
        missing_provenance = [field for field in required_provenance if not row.get(field)]
        if not asset_id or not isinstance(row.get("person_count"), int) or row["person_count"] < 0:
            raise ValueError(f"Manifest dòng {line_number} cần asset_id và person_count không âm")
        if missing_provenance:
            raise ValueError(
                f"Manifest dòng {line_number} thiếu provenance: {', '.join(missing_provenance)}"
            )
        if str(asset_id) in counts:
            raise ValueError(f"Manifest dòng {line_number} có asset_id trùng: {asset_id}")
        counts[str(asset_id)] = row["person_count"]
    return counts


def _passes_filters(hit, filters):
    """Kiểm tra lại filter ở phía evaluator để phát hiện lỗi API/repository.

    Hàm này chỉ là metric correctness; Qdrant vẫn là nơi thực hiện filter thật.
    """
    metadata = hit.get("metadata", {})
    if filters.get("camera_ids") and metadata.get("camera_id") not in filters["camera_ids"]:
        return False
    if filters.get("media_types") and hit.get("media_type") not in filters["media_types"]:
        return False
    if filters.get("tags") and not set(filters["tags"]).issubset(set(metadata.get("tags", []))):
        return False
    timestamp = hit.get("captured_at")
    if timestamp and filters.get("captured_after") and timestamp < filters["captured_after"]:
        return False
    if timestamp and filters.get("captured_before") and timestamp > filters["captured_before"]:
        return False
    return True


def _mean_or_none(values):
    """Tính mean và làm tròn 4 số; không có mẫu thì trả JSON null."""
    return round(mean(values), 4) if values else None


def _sha256(path):
    """Hash file theo block để báo cáo có thể nhận diện đúng dataset/version."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


async def evaluate(path, endpoint, k, score_threshold, split="evaluation", corpus_manifest=None,
                   granularity_override=None, rerank=False, rerank_weight=0.75, verify_shirt_color=False,
                   vlm_rerank=False, vlm_candidates=10, vlm_min_score=None,
                   vlm_max_pixels=65536, vlm_weight=1.0, adaptive=False, learned_router=False):
    """Gửi query đến Visual API và gom metric cho một split.

    Split `dev` gồm cả dev positive và dev no-relevant để so threshold. Split
    `evaluation` chỉ tính Recall trên query có positives; `no_relevant` chỉ đo
    khả năng API trả danh sách rỗng. `all` chạy tất cả nhưng vẫn báo riêng.
    """
    # Đồng nhất lệnh CLI và người gọi trực tiếp hàm evaluate trong Python.
    adaptive = adaptive or learned_router
    policy = "logistic_v1" if learned_router else "margin_v1"
    vlm_rerank = vlm_rerank or adaptive
    router_hashes = set()
    person_counts = load_person_counts(corpus_manifest)
    expected_asset_ids = set(person_counts) if person_counts is not None else None
    rows = load_queries(path, expected_asset_ids)
    if split == "dev":
        rows = [row for row in rows if row["split"] in {"dev", "dev_no_relevant"}]
    elif split != "all":
        rows = [row for row in rows if row["split"] == split]
    if not rows:
        raise ValueError(f"Dataset không có query thuộc split '{split}'.")

    recall_values, precision_values, reciprocal_ranks = [], [], []
    latencies, filter_checks, no_relevant_correct = [], [], []
    subgroup_recall = {"single_person": [], "multi_person": []}
    query_group_recall = defaultdict(list)
    model_ids = set()
    collections = set()
    methods = set()
    vlm_models = set()
    per_query = []

    # Chỉ evaluator gọi HTTP; data validation từ visual_cli không cần httpx.
    import httpx

    # Gọi đúng API thật để điểm evaluation bao gồm encoder và Qdrant như UI.
    async with httpx.AsyncClient(timeout=600 if vlm_rerank else 120) as client:
        for row in rows:
            # Giới hạn corpus ngay tại Qdrant. Chỉ gửi danh sách toàn bộ ảnh
            # đã xem, không gửi nhãn đúng/sai cho bộ xếp hạng.
            judged_ids = set(map(str, row["judged_asset_ids"]))
            filters = dict(row.get("filters", {}))
            filters["asset_ids"] = sorted(judged_ids.intersection(filters.get("asset_ids", judged_ids)))
            request = {
                "query": row["query"],
                "top_k": k,
                "score_threshold": score_threshold,
                "granularity": granularity_override or row.get("granularity", "image"),
                "rerank": rerank,
                "rerank_weight": rerank_weight,
                "verify_shirt_color": verify_shirt_color,
                "vlm_rerank": vlm_rerank,
                "adaptive": adaptive,
                **({"learned_router": True} if learned_router else {}),
                "vlm_candidates": vlm_candidates,
                "vlm_min_score": vlm_min_score,
                "vlm_max_pixels": vlm_max_pixels,
                "vlm_weight": vlm_weight,
                "filters": filters,
            }
            started = perf_counter()
            response = await client.post(endpoint, json=request)
            response.raise_for_status()
            latencies.append((perf_counter() - started) * 1000)
            body = response.json()
            model_ids.add(body.get("model_id", "unknown"))
            methods.add(body["ranking_method"])
            routing = body.get("routing")
            if bool(routing) != adaptive or (adaptive and (
                    routing["policy"] != policy or routing["budget"] != body["vlm_scored"])):
                raise ValueError("API chưa áp dụng đúng chính sách tự động.")
            if learned_router:
                router_hashes.add(routing["model_hash"])
                if len(router_hashes) != 1 or None in router_hashes:
                    raise ValueError("Hệ số router thay đổi giữa lượt đo.")
            if vlm_rerank:
                expected = "vlm_fusion" if vlm_weight < 1 else "qwen3_vl"
                if adaptive and not body["vlm_scored"]:
                    expected = ("clip_crop_max" if rerank and rerank_weight == 1
                                else "clip_crop_boost" if rerank and rerank_weight > 0 else "cosine")
                if (body["ranking_method"] != expected or not body.get("vlm_model")
                        or body.get("vlm_max_pixels") != vlm_max_pixels
                        or body.get("vlm_weight") != vlm_weight
                        or body.get("vlm_min_score") != vlm_min_score):
                    raise ValueError("API chưa trả thông tin VLM, không dùng kết quả này để so sánh.")
                vlm_models.add(body["vlm_model"])
            if rerank:
                if body.get("rerank_weight") != rerank_weight or not body.get("person_collection"):
                    raise ValueError("API chưa nạp đúng cấu hình rerank. Hãy khởi động lại Visual API.")
                collections.add(body["person_collection"])
            hits = body["results"][:k]
            if any(str(hit["asset_id"]) not in judged_ids for hit in hits):
                raise ValueError("API trả ảnh ngoài corpus. Kiểm tra bộ lọc asset_ids.")
            details = {
                "latency_ms": round(latencies[-1], 2),
                "vlm_scored": body.get("vlm_scored", 0),
                "ranking_method": body["ranking_method"],
                "routing": routing,
                "shirt_color": body.get("shirt_color"),
                "top_results": [
                    {key: hit[key] for key in ("asset_id", "score", "image_score", "crop_score", "color_source",
                                               "retrieval_rank", "retrieval_score", "vlm_score")
                     if hit.get(key) is not None} for hit in hits
                ],
            }
            retrieved_ids = [str(hit["asset_id"]) for hit in hits]
            relevant = set(map(str, row["relevant_asset_ids"]))
            found = relevant.intersection(retrieved_ids)

            # Empty result được xem là thỏa filter; nếu có hit thì từng hit phải hợp lệ.
            filter_checks.append(all(_passes_filters(hit, request["filters"]) for hit in hits))
            if row["split"] in {"dev_no_relevant", "no_relevant"}:
                no_relevant_correct.append(not hits)
                per_query.append({
                    "query_id": row["query_id"], "split": row["split"], "query": row["query"],
                    "granularity": granularity_override or row.get("granularity", "image"),
                    "returned_count": len(hits), "no_relevant_correct": not hits,
                    **details,
                })
                continue

            # Recall@K là tỷ lệ positive đã tìm được, không phải chỉ báo có/không.
            recall_values.append(len(found) / len(relevant))
            if row.get("query_group"):
                query_group_recall[row["query_group"]].append(len(found) / len(relevant))
            precision_values.append(len(found) / k)
            # Hạng bắt đầu từ 1; MRR lấy nghịch đảo hạng của positive đầu tiên.
            ranks = [retrieved_ids.index(asset_id) + 1 for asset_id in found]
            reciprocal_ranks.append(1 / min(ranks) if ranks else 0.0)
            per_query.append({
                "query_id": row["query_id"], "split": row["split"], "query": row["query"],
                "granularity": granularity_override or row.get("granularity", "image"),
                "query_group": row.get("query_group"),
                "relevant_count": len(relevant), "relevant_found_at_k": len(found),
                "recall_at_k": len(found) / len(relevant),
                "precision_at_k": len(found) / k,
                "reciprocal_rank": 1 / min(ranks) if ranks else 0.0,
                "relevant_ids_found": sorted(found),
                "unknown_ids_retrieved": sorted(set(map(str, row.get("unknown_asset_ids", []))) & set(retrieved_ids)),
                **details,
            })

            # Phân tích nhóm dùng positive IDs trong corpus; không đổi metric chính.
            if person_counts is not None:
                for group, predicate in (
                    ("single_person", lambda count: count == 1),
                    ("multi_person", lambda count: count >= 2),
                ):
                    group_relevant = {
                        asset_id for asset_id in relevant
                        if asset_id in person_counts and predicate(person_counts[asset_id])
                    }
                    if group_relevant:
                        subgroup_recall[group].append(
                            len(group_relevant.intersection(retrieved_ids)) / len(group_relevant)
                        )

    # Nearest-rank p95 giúp báo thời gian chậm ở cuối phân bố request.
    ordered = sorted(latencies)
    p95 = ordered[max(0, int(0.95 * len(ordered) + 0.999) - 1)]
    evaluation_queries = sum(row["split"] == "evaluation" for row in rows)
    no_relevant_queries = sum(row["split"] in {"dev_no_relevant", "no_relevant"} for row in rows)
    if (not adaptive and len(methods) != 1) or len(collections) > 1 or len(vlm_models) > 1:
        raise ValueError("Cấu hình API thay đổi trong quá trình đo.")
    report = {
        "split": split,
        "queries": len(rows),
        "positive_queries": len(recall_values),
        "evaluation_queries": evaluation_queries,
        "no_relevant_queries": no_relevant_queries,
        "k": k,
        "score_threshold": score_threshold,
        "granularity": granularity_override or "per-query",
        "rerank": rerank,
        "rerank_weight": rerank_weight,
        "ranking_method": "adaptive" if adaptive else methods.pop(),
        "routing_policy": policy if adaptive else None,
        "router_hash": next(iter(router_hashes), None),
        "vlm_calls": sum(item["vlm_scored"] > 0 for item in per_query),
        "person_collection": next(iter(collections), None),
        "verify_shirt_color": verify_shirt_color,
        "vlm_model": next(iter(vlm_models), None),
        "vlm_candidates": vlm_candidates if vlm_rerank else None,
        "vlm_min_score": vlm_min_score,
        "vlm_max_pixels": vlm_max_pixels if vlm_rerank else None,
        "vlm_weight": vlm_weight if vlm_rerank else None,
        "vlm_scored": sum(item["vlm_scored"] for item in per_query),
        "model_ids": sorted(model_ids),
        "mean_recall_at_k": _mean_or_none(recall_values),
        "mean_precision_at_k": _mean_or_none(precision_values),
        "mrr": _mean_or_none(reciprocal_ranks),
        "no_relevant_correct_rate": _mean_or_none(no_relevant_correct),
        "filter_pass_rate": _mean_or_none([float(value) for value in filter_checks]),
        "unknown_asset_labels": sum(len(row.get("unknown_asset_ids", [])) for row in rows),
        "latency_mean_ms": round(mean(latencies), 2),
        "latency_p95_ms": round(p95, 2),
        "per_query": per_query,
    }
    if person_counts is not None:
        report["mean_recall_at_k_by_relevant_image_group"] = {
            group: _mean_or_none(values) for group, values in subgroup_recall.items()
        }
    if query_group_recall:
        report["mean_recall_at_k_by_query_group"] = {
            group: _mean_or_none(values) for group, values in query_group_recall.items()
        }
    return report


def main(argv=None):
    """Parse CLI, giới hạn threshold sweep vào dev, rồi in JSON report."""
    parser = argparse.ArgumentParser(prog="trustrag-visual-eval")
    parser.add_argument("--dataset", required=True, help="Ground Truth JSONL")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8020/visual/search")
    parser.add_argument("--split", choices=["dev", "dev_no_relevant", "evaluation", "no_relevant", "all"], default="evaluation")
    parser.add_argument("--corpus-manifest", help="JSONL có asset_id và person_count để chia nhóm")
    parser.add_argument("--score-threshold", type=float, default=0.24)
    parser.add_argument(
        "--granularity", choices=["image", "person", "hybrid"],
        help="ghi đè chế độ search để so sánh toàn ảnh, crop người hoặc hybrid",
    )
    parser.add_argument("--rerank", action="store_true", help="rerank Top-50 ứng viên toàn ảnh bằng điểm crop người")
    parser.add_argument("--verify-shirt-color", action="store_true", help="lọc màu áo khi bật --rerank")
    parser.add_argument("--vlm-rerank", action="store_true", help="chấm lại ảnh gốc bằng Qwen3-VL local")
    parser.add_argument("--adaptive", action="store_true", help="tự quyết định khi nào gọi Qwen và số ảnh cần chấm")
    parser.add_argument("--learned-router", action="store_true", help="dùng Logistic Regression thay quy tắc margin")
    parser.add_argument("--vlm-candidates", type=int, default=10, help="số ảnh tối đa đưa vào VLM")
    parser.add_argument("--vlm-max-pixels", type=int, choices=(65536, 131072), default=65536)
    parser.add_argument("--vlm-weight", type=float, default=1.0, help="trọng số Qwen trong [0,1]")
    parser.add_argument("--vlm-min-score", type=float, help="loại điểm VLM thấp, độc lập với cosine")
    parser.add_argument("--rerank-weight", type=float, default=0.75, help="mức tăng từ crop: 0=baseline, 1=max crop")
    parser.add_argument("--threshold-grid", help="Thử nhiều ngưỡng trên development set, ví dụ 0.18,0.22,0.26")
    parser.add_argument("--output", help="Lưu JSON report để so sánh các lần chạy")
    parser.add_argument("-k", type=int, default=5)
    args = parser.parse_args(argv)
    if args.learned_router:
        args.adaptive = True
    if args.adaptive:
        args.vlm_rerank = True
    if not 1 <= args.k <= 50:
        parser.error("k phải nằm trong [1, 50]")
    if args.vlm_rerank and (not args.k <= args.vlm_candidates <= 50 or args.granularity not in (None, "image")):
        parser.error("VLM cần toàn ảnh và k <= vlm-candidates <= 50")
    if args.vlm_min_score is not None and (not args.vlm_rerank or not 0 <= args.vlm_min_score <= 1):
        parser.error("--vlm-min-score cần --vlm-rerank và giá trị trong [0,1]")
    if not 0 <= args.vlm_weight <= 1:
        parser.error("--vlm-weight cần giá trị trong [0,1]")
    vlm_options = dict(vlm_rerank=args.vlm_rerank, vlm_candidates=args.vlm_candidates, adaptive=args.adaptive,
                       learned_router=args.learned_router,
                       vlm_max_pixels=args.vlm_max_pixels, vlm_weight=args.vlm_weight,
                       vlm_min_score=args.vlm_min_score)
    if args.verify_shirt_color and not args.rerank:
        parser.error("--verify-shirt-color cần --rerank")
    if args.rerank and args.granularity not in (None, "image"):
        parser.error("--rerank chỉ hỗ trợ --granularity image")
    if not -1 <= args.score_threshold <= 1:
        parser.error("score-threshold phải nằm trong [-1, 1]")
    if not 0 <= args.rerank_weight <= 1:
        parser.error("rerank-weight phải nằm trong [0, 1]")
    if args.threshold_grid:
        if args.split != "dev":
            parser.error("threshold-grid chỉ được dùng với --split dev để giữ test set độc lập")
        try:
            thresholds = [float(value.strip()) for value in args.threshold_grid.split(",")]
        except ValueError:
            parser.error("threshold-grid cần là danh sách số phân tách bằng dấu phẩy")
        if not thresholds or any(not -1 <= value <= 1 for value in thresholds):
            parser.error("mọi threshold phải nằm trong [-1, 1]")
        reports = [asyncio.run(evaluate(
            args.dataset, args.endpoint, args.k, threshold, "dev", args.corpus_manifest,
            args.granularity, args.rerank, args.rerank_weight, args.verify_shirt_color, **vlm_options,
        )) for threshold in thresholds]
        report = {"threshold_sweep": reports}
    else:
        report = asyncio.run(evaluate(
            args.dataset, args.endpoint, args.k, args.score_threshold, args.split,
            args.corpus_manifest, args.granularity, args.rerank, args.rerank_weight, args.verify_shirt_color, **vlm_options,
        ))
    # Lưu dấu dataset và thời điểm chạy để report không bị tách khỏi dữ liệu đã đo.
    report["dataset_sha256"] = _sha256(args.dataset)
    if args.corpus_manifest:
        report["corpus_manifest_sha256"] = _sha256(args.corpus_manifest)
    report["created_at_utc"] = datetime.now(timezone.utc).isoformat()
    output_text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(output_text + "\n", encoding="utf-8")
    print(output_text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
