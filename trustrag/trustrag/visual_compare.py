"""Dựng báo cáo HTML offline của thí nghiệm VLM, không gọi lại mô hình."""
import hashlib
import argparse
import json
from html import escape
from pathlib import Path

from .visual_eval import load_queries


def render_query(row, truth, assets):
    """Gắn màu nhãn bằng Ground Truth sau khi API đã xếp hạng xong."""
    cards = []
    for rank, hit in enumerate(row["top_results"], 1):
        key = hit["asset_id"]
        asset = assets[key]
        if key in truth["relevant_asset_ids"]:
            style, label = "good", "Đúng"
        elif key in truth.get("unknown_asset_ids", []):
            style, label = "unknown", "Chưa rõ"
        else:
            style, label = "bad", "Sai"
        # Chỉ mở file trong thư mục dữ liệu, không dùng URL từ đầu vào truy vấn.
        root = Path("data/visual").resolve()
        path = (root / asset["path"]).resolve(strict=True).relative_to(root)
        src = "../../data/visual/" + escape(path.as_posix())
        credit = escape(f'{asset["attribution"]} · {asset["license"]}')
        previous = f'#{hit["retrieval_rank"]} → ' if "retrieval_rank" in hit else ""
        score = "Điểm cuối" if "vlm_score" in hit else "Điểm"
        detail = (f'<small>Trước VLM {hit["retrieval_score"]:.4f} · Qwen {hit["vlm_score"]:.4f}</small>'
                  if "vlm_score" in hit else "")
        cards.append(f"""
            <article class="{style}"><a href="{src}" target="_blank" rel="noopener">
            <img src="{src}" loading="lazy" alt="{escape(key)}"></a>
            <b>{previous}#{rank} · {label}</b><span>{score} {hit["score"]:.4f}</span>
            {detail}<small>{escape(key)}</small><details><summary>Nguồn</summary>{credit}</details></article>""")
    return '<div class="grid">' + "".join(cards) + "</div>" if cards else "<p>Không trả ảnh.</p>"


def render_comparison(queries, assets, reports, output):
    """Tạo cùng một giao diện cho lần chạy API và lần tính lại từ điểm đã lưu."""
    parts = ["""<!doctype html><html lang="vi"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>TrustRAG · So sánh VLM</title><style>
    body{max-width:1240px;margin:auto;padding:24px;font:16px/1.45 system-ui;color:#18392e;background:#f5f7f4}
    h2{margin-top:40px;border-top:1px solid #bdcdc4;padding-top:18px}
    h3{font-size:16px;margin-bottom:8px}small,span,b{display:block}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(180px,100%),1fr));gap:10px}
    article{border-radius:10px;padding:10px;background:white;overflow-wrap:anywhere}
    img{width:100%;height:160px;object-fit:contain;background:#edf1ef;border-radius:6px}
    .good b{color:#05714d}.unknown b{color:#966000}.bad b{color:#ae3535}
    summary{cursor:pointer}details,small{font-size:12px;color:#51685d}
    table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:7px;border-bottom:1px solid #bdcdc4}
    </style><h1>TrustRAG · So sánh xếp hạng ảnh</h1>
    <p>100 ảnh · Top-5 · Ngưỡng CLIP 0,22 · Qwen chấm tối đa 10 ảnh.
    Mũi tên chỉ hạng trước và sau Qwen. Bấm vào ảnh để xem bản gốc.</p>
    <table><tr><th>Phương pháp</th><th>Recall@5</th><th>Precision@5</th><th>MRR@5</th><th>Trả rỗng đúng</th>"""]
    show_cost = all("vlm_calls" in report for _, report in reports)
    if show_cost:
        parts.append("<th>TB / câu</th><th>P95</th><th>Lần gọi / ảnh chấm</th>")
    parts.append("</tr>")
    runs = []
    for title, report in reports:
        title = escape(title)
        runs.append((title, {row["query_id"]: row for row in report["per_query"]}))
        timing = ""
        if show_cost:
            timing = (f'<td>{report["latency_mean_ms"]/1000:.3f} s</td>'
                      f'<td>{report["latency_p95_ms"]/1000:.3f} s</td>'
                      f'<td>{report["vlm_calls"]} / {report["vlm_scored"]}</td>')
        parts.append(f"""<tr><td>{title}</td><td>{report["mean_recall_at_k"]:.2%}</td>
            <td>{report["mean_precision_at_k"]:.0%}</td><td>{report["mrr"]:.4f}</td>
            <td>{report["no_relevant_correct_rate"]:.0%}</td>{timing}</tr>""")
    parts.append('</table><h2 id="queries">Chọn câu để xem ảnh</h2>')
    for i, truth in enumerate(queries):
        parts.append(f'<p><a href="#q{i}">{escape(truth["query"])}</a></p>')
    for i, truth in enumerate(queries):
        parts.append(f'<h2 id="q{i}">{escape(truth["query"])}</h2><p>{len(truth["relevant_asset_ids"])} ảnh đúng trong kho · <a href="#queries">Danh sách câu</a></p>')
        for title, rows in runs:
            row = rows[truth["query_id"]]
            timing = f' · {row["latency_ms"]/1000:.2f} giây' if "latency_ms" in row else ""
            hits = row["top_results"]
            found = sum(hit["asset_id"] in truth["relevant_asset_ids"] for hit in hits)
            parts.append(f'<h3>{title}{timing} · {found} đúng trên {len(hits)} ảnh trả về</h3>')
            if decision := row.get("routing"):
                reason = {
                    "learned_skip": "Router giữ thứ tự CLIP", "learned_head": "Router chấm nhóm đầu",
                    "learned_all": "Router chấm toàn bộ ứng viên",
                    "empty": "Không còn ứng viên", "single": "Chỉ có một ảnh",
                    "zero_weight": "Trọng số Qwen bằng 0", "required_filter": "Bắt buộc lọc điểm Qwen",
                    "close_cutoff": "Hạng 5 và 6 sát điểm, mở rộng danh sách",
                    "close_lead": "Hai hạng đầu sát điểm, chỉ chấm Top-5",
                    "separated": "Điểm tách biệt, giữ thứ tự CLIP",
                }[decision["reason"]]
                parts.append(f'<p>{reason} · Qwen chấm {decision["budget"]}/{decision["available"]} ảnh</p>')
            parts.append(render_query(row, truth, assets))
    output.write_text("\n".join(parts) + "</html>", encoding="utf-8")


def main():
    """Đối chiếu các báo cáo cùng dataset, cùng K và ngưỡng trước khi ghép."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adaptive", action="store_true", help="So sánh tắt, luôn bật và tự động gọi Qwen")
    parser.add_argument("--learned-router", action="store_true", help="So sánh hai router")
    args = parser.parse_args()
    folder = Path("store/visual-reports")
    dataset = Path("data/visual/eval/queries-dev.jsonl")
    assets = {a["asset_id"]: a for a in map(json.loads, Path("data/visual/manifest.jsonl").read_text("utf-8").splitlines())}
    queries = load_queries(dataset, set(assets))
    digest = hashlib.sha256(dataset.read_bytes()).hexdigest()
    reports = []
    configs = [
        ("before", "Crop và lọc màu"), ("after", "Crop và lọc màu + Qwen"),
        ("clip", "CLIP toàn ảnh"), ("vlm", "CLIP toàn ảnh + Qwen"),
    ]
    prefix = "dev-vlm"
    if args.adaptive:
        prefix = "adaptive"
        configs = [("fast", "Crop + màu"), ("always", "Luôn chấm khi có ảnh"), ("auto", "Tự động")]
    if args.learned_router:
        prefix = "route"
        configs = [("margin", "Adaptive theo quy tắc"), ("learned", "Logistic Regression")]
    for name, title in configs:
        report = json.loads((folder / f"{prefix}-{name}.json").read_text("utf-8"))
        if (report["dataset_sha256"], report["k"], report["score_threshold"]) != (digest, 5, 0.22):
            raise ValueError(f"Báo cáo {name} khác dataset, K hoặc ngưỡng.")
        reports.append((title, report))
    if args.learned_router:
        first, second = [r for _, r in reports]
        if (first["routing_policy"], second["routing_policy"]) != ("margin_v1", "logistic_v1"):
            raise ValueError("Sai phiên bản router.")
        for field in ("model_ids", "person_collection", "rerank_weight", "verify_shirt_color", "granularity",
                      "vlm_model", "vlm_max_pixels", "vlm_candidates", "vlm_min_score", "vlm_weight"):
            if first[field] != second[field]:
                raise ValueError(f"Hai lượt đo khác nhau ở {field}")
    elif args.adaptive:
        fast, always, auto = [report for _, report in reports]
        for field in ("model_ids", "person_collection", "rerank_weight", "verify_shirt_color", "granularity"):
            if not fast[field] == always[field] == auto[field]:
                raise ValueError(f"Các lượt đo khác nhau ở {field}")
        for field in ("vlm_model", "vlm_max_pixels", "vlm_candidates", "vlm_min_score", "vlm_weight"):
            if always[field] != auto[field]:
                raise ValueError(f"Hai lượt Qwen khác nhau ở {field}")
        if (fast["vlm_model"] or not always["vlm_model"] or always["routing_policy"]
                or auto["routing_policy"] != "margin_v1" or auto["vlm_candidates"] != 10):
            raise ValueError("Báo cáo không đúng ba chế độ cần đo.")
    render_comparison(queries, assets, reports, folder / f"{prefix}-compare.html")


if __name__ == "__main__":
    main()
