"""Tuyển ứng viên Open Images và tạo manifest sau khi người dùng duyệt.

Open Images labels chỉ dùng để shortlist. Người dùng vẫn phải xem từng ảnh,
xác nhận license/source và gán person_count/attribute Ground Truth thủ công.
"""
import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path


TARGET_NAMES = {
    "person": {"person"},
    "clothing": {"clothing"},
    "backpack": {"backpack"},
    "handbag": {"handbag", "shoulder bag", "bag"},
}


def load_class_ids(path):
    """Đọc CSV class descriptions không header và tìm MID theo tên lớp.

    Tên class được tra từ file chính thức thay vì ghi cứng MID trong code,
    vì MID và cách viết class nên luôn được đối chiếu với metadata tải về.
    """
    found = defaultdict(set)
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        for row in csv.reader(file):
            if len(row) < 2:
                continue
            mid, description = row[0].strip(), row[1].strip().casefold()
            for key, aliases in TARGET_NAMES.items():
                if description in aliases:
                    found[key].add(mid)
    if not found["person"] or not found["clothing"]:
        raise ValueError("class descriptions cần có Person và Clothing.")
    return dict(found)


def collect_candidate_stats(box_csv, class_ids):
    """Quét bbox CSV và lấy ảnh có person/clothing cùng các dấu hiệu đa dạng.

    Box annotations chỉ giúp lấy mẫu có người/quần áo/túi và ước lượng số box
    person. Số box không phải Ground Truth person_count cuối cùng; phải kiểm tra
    lại bằng mắt vì Open Images annotations có thể không liệt kê mọi đối tượng.
    """
    target_to_group = {
        label_id: group
        for group, ids in class_ids.items()
        for label_id in ids
    }
    stats = defaultdict(lambda: {"labels": set(), "person_boxes": 0})
    with Path(box_csv).open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            group = target_to_group.get(row.get("LabelName", ""))
            if not group:
                continue
            item = stats[row["ImageID"]]
            item["labels"].add(group)
            if group == "person":
                item["person_boxes"] += 1
    return {
        image_id: value for image_id, value in stats.items()
        if "person" in value["labels"] and "clothing" in value["labels"]
    }


def choose_stratified_ids(stats, limit, seed):
    """Chọn ID có tính tái lập, ưu tiên ảnh đông người và có nhãn túi.

    Đây chỉ là cách tạo shortlist đa dạng. Người duyệt vẫn quyết định ảnh nào
    vào corpus cuối cùng và có thể thay ảnh không phù hợp.
    """
    rng = random.Random(seed)
    groups = {
        "multi_person": [key for key, row in stats.items() if row["person_boxes"] >= 2],
        "bag": [key for key, row in stats.items() if row["labels"] & {"backpack", "handbag"}],
        "person_clothing": list(stats),
    }
    selected = []
    selected_set = set()
    quota = max(1, limit // len(groups))
    for candidates in groups.values():
        rng.shuffle(candidates)
        added = 0
        for image_id in candidates:
            if image_id not in selected_set:
                selected.append(image_id)
                selected_set.add(image_id)
                added += 1
                if added >= quota or len(selected) >= limit:
                    break
    remaining = [key for key in stats if key not in selected_set]
    rng.shuffle(remaining)
    selected.extend(remaining[:max(0, limit - len(selected))])
    return selected[:limit]


def shortlist(image_info_csv, box_csv, class_descriptions, output, limit=300, seed=42):
    """Tạo CSV shortlist có URL/license/attribution cho người duyệt thủ công."""
    class_ids = load_class_ids(class_descriptions)
    stats = collect_candidate_stats(box_csv, class_ids)
    selected_ids = set(choose_stratified_ids(stats, limit, seed))
    output_rows = []
    with Path(image_info_csv).open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            image_id = row.get("ImageID")
            if image_id not in selected_ids:
                continue
            output_rows.append({
                "asset_id": f"oi_{image_id}",
                "image_id": image_id,
                "split": row.get("Subset", ""),
                "path": f"data/visual/images/{image_id}.jpg",
                "source_url": row.get("OriginalURL", ""),
                # Thumbnail dùng cho trang duyệt nhanh; corpus cuối có thể tải bản gốc.
                "thumbnail_url": row.get("Thumbnail300KURL", ""),
                "landing_url": row.get("OriginalLandingURL", ""),
                "license": row.get("License", ""),
                "author": row.get("Author", ""),
                "author_profile_url": row.get("AuthorProfileURL", ""),
                "attribution": " / ".join(filter(None, [row.get("Author", ""), row.get("AuthorProfileURL", "")])),
                "title": row.get("Title", ""),
                "suggested_person_box_count": stats[image_id]["person_boxes"],
                "candidate_signals": ",".join(sorted(stats[image_id]["labels"])),
                "license_verified": "pending",
                "review_status": "pending",
                "person_count": "",
            })

    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "asset_id", "image_id", "split", "path", "source_url", "thumbnail_url", "landing_url",
        "license", "author", "author_profile_url", "attribution", "title", "suggested_person_box_count",
        "candidate_signals", "license_verified", "review_status", "person_count",
    ]
    with output_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(output_rows)
    return len(output_rows)


def build_manifest(reviewed_csv, output, root):
    """Xuất JSONL index manifest chỉ từ ảnh đã duyệt và file local tồn tại.

    Người dùng đánh `review_status=approved`, `license_verified=yes`, điền
    person_count đã kiểm tra và tải file vào path trước khi chạy lệnh này.
    """
    root = Path(root)
    rows = []
    seen = set()
    with Path(reviewed_csv).open(encoding="utf-8-sig", newline="") as file:
        for line_number, row in enumerate(csv.DictReader(file), 2):
            if row.get("review_status", "").casefold() != "approved":
                continue
            if row.get("license_verified", "").casefold() != "yes":
                raise ValueError(f"Dòng {line_number}: ảnh approved phải có license_verified=yes")
            required = ("asset_id", "path", "source_url", "license", "attribution", "person_count")
            missing = [field for field in required if not row.get(field)]
            if missing:
                raise ValueError(f"Dòng {line_number} thiếu: {', '.join(missing)}")
            asset_id = row["asset_id"]
            if asset_id in seen:
                raise ValueError(f"asset_id bị trùng: {asset_id}")
            seen.add(asset_id)
            image_path = Path(row["path"])
            if not image_path.is_absolute():
                image_path = root / image_path
            if not image_path.is_file():
                raise ValueError(f"Không thấy ảnh đã duyệt ở dòng {line_number}: {image_path}")
            try:
                person_count = int(row["person_count"])
            except ValueError as exc:
                raise ValueError(f"person_count phải là số nguyên ở dòng {line_number}") from exc
            if person_count < 0:
                raise ValueError(f"person_count không được âm ở dòng {line_number}")
            rows.append({
                "asset_id": asset_id,
                "source_image_id": row.get("image_id", ""),
                "path": str(image_path.resolve()),
                "media_type": "image",
                "source_url": row["source_url"],
                "license": row["license"],
                "attribution": row["attribution"],
                "person_count": person_count,
            })
    if not rows:
        raise ValueError("Chưa có ảnh nào vừa approved vừa license-verified.")
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    return len(rows)


def write_download_ids(reviewed_csv, output):
    """Tạo file ID theo format downloader sau khi license/ảnh được duyệt.

    Chỉ hàng đã `approved` và `license_verified=yes` được đưa vào danh sách,
    để không tải toàn bộ shortlist trước khi kiểm tra quyền sử dụng.
    """
    ids = []
    seen = set()
    with Path(reviewed_csv).open(encoding="utf-8-sig", newline="") as file:
        for line_number, row in enumerate(csv.DictReader(file), 2):
            if row.get("review_status", "").casefold() != "approved":
                continue
            if row.get("license_verified", "").casefold() != "yes":
                raise ValueError(f"Dòng {line_number}: approved cần license_verified=yes")
            image_id, split = row.get("image_id"), row.get("split")
            if not image_id or not split:
                raise ValueError(f"Dòng {line_number} thiếu image_id hoặc split")
            item = f"{split}/{image_id}"
            if item in seen:
                raise ValueError(f"Image ID bị trùng: {item}")
            ids.append(item)
            seen.add(item)
    if not ids:
        raise ValueError("Chưa có ứng viên nào được duyệt và xác minh license.")
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(ids) + "\n", encoding="utf-8")
    return len(ids)


def main(argv=None):
    """CLI gồm bước tạo shortlist và bước xuất manifest ảnh đã duyệt."""
    parser = argparse.ArgumentParser(prog="trustrag-visual-dataset")
    sub = parser.add_subparsers(dest="command", required=True)
    candidates = sub.add_parser("shortlist", help="lọc ứng viên từ CSV chính thức Open Images")
    candidates.add_argument("--image-info", required=True)
    candidates.add_argument("--box-annotations", required=True)
    candidates.add_argument("--class-descriptions", required=True)
    candidates.add_argument("--output", default="data/visual/eval/open-images-candidates.csv")
    candidates.add_argument("--limit", type=int, default=300)
    candidates.add_argument("--seed", type=int, default=42)
    manifest = sub.add_parser("manifest", help="xuất corpus JSONL từ CSV đã được duyệt")
    manifest.add_argument("--reviewed-csv", required=True)
    manifest.add_argument("--output", default="data/visual/eval/corpus.jsonl")
    manifest.add_argument("--root", default=".")
    download = sub.add_parser("download-list", help="tạo danh sách ID cho downloader chính thức")
    download.add_argument("--reviewed-csv", required=True)
    download.add_argument("--output", default="data/visual/eval/open-images-approved.txt")
    args = parser.parse_args(argv)

    if args.command == "shortlist":
        if args.limit < 1:
            parser.error("limit cần lớn hơn 0")
        count = shortlist(args.image_info, args.box_annotations, args.class_descriptions,
                          args.output, args.limit, args.seed)
        print(f"Đã tạo {count} ứng viên tại {args.output}; cần duyệt thủ công trước khi index.")
    elif args.command == "manifest":
        count = build_manifest(args.reviewed_csv, args.output, args.root)
        print(f"Đã xuất manifest {count} ảnh đã duyệt tại {args.output}.")
    else:
        count = write_download_ids(args.reviewed_csv, args.output)
        print(f"Đã ghi {count} ID đã duyệt cho Open Images downloader tại {args.output}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
