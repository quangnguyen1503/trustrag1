"""Huấn luyện ngoại tuyến từ các lượt chấm thật, không sửa Ground Truth đã duyệt."""
import argparse
from collections import Counter
import json
from pathlib import Path

from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from .visual.learned import MODEL, FEATURES, features, predict
from .visual_eval import _sha256, load_queries
from .visual_vlm_experiment import candidates

TRAIN = Path("data/visual/eval/route-train-draft.jsonl")
REPORTS = Path("store/visual-reports")


def label(hits, relevant):
    """Thử ba quyết định trên cùng pool. Khi chất lượng hòa, ưu tiên chi phí thấp."""
    metrics = {}
    for action, limit in [("skip", 0), ("head", 5), ("all", len(hits))]:
        ordered = sorted(hits[:limit], key=lambda h: -h["vlm_score"]) if limit else hits
        ranks = [i for i, h in enumerate(ordered[:5], 1) if h["asset_id"] in relevant]
        # Cùng một câu nên tối đa số ảnh đúng cũng tối đa Recall của câu.
        metrics[action] = (len(ranks), 1 / ranks[0] if ranks else 0, -min(limit, len(hits)))
    return max(metrics, key=metrics.get), metrics


def fit(rows):
    """Học ba lựa chọn nếu có ví dụ cho cả ba. Không tạo thêm nhãn giả cho lớp thiếu."""
    x = [row["x"] for row in rows]
    y = [row["action"] for row in rows]
    if len(set(y)) < 2:
        raise ValueError("Chưa đủ hai lớp quyết định, cần thêm truy vấn huấn luyện.")
    scaler = StandardScaler().fit(x)
    z = scaler.transform(x)
    # sklearn mới chuyển từ C sang alpha = 1/C. Giữ cùng mức phạt trên cả hai phiên bản.
    penalty = {"alpha": 1 / 0.3} if "alpha" in LogisticRegression().get_params() else {"C": 0.3}
    clf = LogisticRegression(**penalty, class_weight="balanced", max_iter=500).fit(z, y)
    model = dict(features=FEATURES, classes=clf.classes_.tolist(), coef=clf.coef_.tolist(),
                 intercept=clf.intercept_.tolist(), mean=scaler.mean_.tolist(), scale=scaler.scale_.tolist())
    if [predict(model, v) for v in x] != clf.predict(z).tolist():
        raise ValueError("Hệ số xuất ra chưa tái tạo được dự đoán.")
    return model


def main():
    """Kiểm tra tách tập theo câu, tạo nhãn hành động, lưu hệ số và nhật ký để duyệt."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=TRAIN)
    parser.add_argument("--pool", type=Path, default=REPORTS / "route-train-pool.json")
    parser.add_argument("--output", type=Path, default=MODEL)
    args = parser.parse_args()
    manifest = Path("data/visual/manifest.jsonl")
    ids = {json.loads(line)["asset_id"] for line in manifest.read_text("utf8").splitlines()}
    train = load_queries(args.dataset, ids)
    reserved = load_queries(TRAIN.with_name("queries-dev.jsonl"), ids)
    blocked = {q["query"].strip().casefold() for q in reserved}
    if any(q["split"] != "dev" or q["query"].strip().casefold() in blocked for q in train):
        raise ValueError("Tập học chứa câu dành cho đánh giá.")
    pool_file = args.pool
    report = json.loads(pool_file.read_text("utf8"))
    pools = candidates(report, train, _sha256(args.dataset), 131072, crop=True)
    rows = []
    for q in train:
        hits = pools[q["query_id"]]
        if len(hits) < 2:
            continue  # Nhánh bắt buộc, không có thứ hạng để học.
        action, metrics = label(hits, set(q["relevant_asset_ids"]))
        rows.append(dict(query_id=q["query_id"], action=action, metrics=metrics,
                         x=features([h["retrieval_score"] for h in hits], q["query"])))
    model = fit(rows)
    model.update(train_hash=_sha256(args.dataset), pool_hash=_sha256(pool_file), counts=dict(Counter(r["action"] for r in rows)))
    REPORTS.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(model, indent=2) + "\n", encoding="utf8")
    (REPORTS / "route-labels.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
    print(model["counts"])


if __name__ == "__main__":
    main()
