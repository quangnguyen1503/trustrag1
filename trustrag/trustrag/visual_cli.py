"""CLI tối thiểu để lập chỉ mục ảnh local cho Visual Retrieval."""
import argparse
import json

from .visual.indexing import index_manifest, index_person_crops


def main(argv=None):
    """Điểm vào cho hai việc: index ảnh và kiểm tra bộ evaluation.

    `index` tạo/ghi vector vào Qdrant. `validate-eval` đọc manifest và query
    JSONL để phát hiện lỗi dữ liệu trước khi khởi động API hoặc tính metric.
    """
    parser = argparse.ArgumentParser(prog="trustrag-visual")
    sub = parser.add_subparsers(dest="command", required=True)
    index = sub.add_parser("index", help="encode ảnh trong manifest và upsert vào Qdrant local")
    index.add_argument("--manifest", required=True)
    index.add_argument("--qdrant-path", default="store/visual-qdrant")
    index.add_argument("--collection", default="visual_images_v1")
    crop = sub.add_parser("index-person-crops", help="index person crops thử nghiệm từ Open Images boxes")
    crop.add_argument("--manifest", required=True, help="corpus manifest có source_image_id và path")
    crop.add_argument("--box-annotations", required=True, help="CSV bbox có cùng split với corpus ảnh")
    crop.add_argument("--qdrant-path", default="store/visual-qdrant")
    crop.add_argument("--collection", default="visual_persons_v1")
    crop.add_argument("--person-class-id", default="/m/01g317")
    crop.add_argument("--margin", type=float, default=0.08)
    validate = sub.add_parser("validate-eval", help="kiểm tra corpus và Ground Truth trước khi chạy API")
    validate.add_argument("--corpus-manifest", required=True)
    validate.add_argument("--dataset", required=True)
    validate.add_argument("--strict-mvp", action="store_true", help="yêu cầu 100 ảnh, 20 evaluation, 3 no-relevant và 5–10 dev")
    # argparse chọn đúng nhóm tham số dựa trên subcommand người dùng nhập.
    args = parser.parse_args(argv)

    if args.command == "index":
        count = index_manifest(args.manifest, args.qdrant_path, args.collection)
        print(f"Đã lập chỉ mục {count} ảnh vào {args.collection}.")
        return 0

    if args.command == "index-person-crops":
        if not 0 <= args.margin <= 0.5:
            parser.error("margin cần nằm trong [0, 0.5]")
        result = index_person_crops(
            args.manifest, args.box_annotations, args.qdrant_path,
            args.collection, args.person_class_id, args.margin,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    # Import hàm kiểm tra tại nhánh này; lệnh index không dùng evaluator.
    from .visual_eval import load_person_counts, load_queries

    # Manifest vừa cung cấp danh sách asset vừa giúp xác nhận mỗi query đã xét đủ ảnh.
    person_counts = load_person_counts(args.corpus_manifest)
    rows = load_queries(args.dataset, set(person_counts))
    # Đếm split để người dùng thấy quy mô từng phần trước khi chạy evaluation.
    counts = {
        "corpus_images": len(person_counts),
        "dev_queries": sum(row["split"] in {"dev", "dev_no_relevant"} for row in rows),
        "evaluation_queries": sum(row["split"] == "evaluation" for row in rows),
        "no_relevant_queries": sum(row["split"] == "no_relevant" for row in rows),
        "dev_no_relevant_queries": sum(row["split"] == "dev_no_relevant" for row in rows),
    }
    if args.strict_mvp:
        # Chế độ strict xác nhận baseline đúng quy mô đã chốt trong tài liệu.
        if counts["corpus_images"] != 100:
            parser.error(f"MVP cần 100 ảnh, hiện có {counts['corpus_images']}")
        if counts["evaluation_queries"] != 20 or counts["no_relevant_queries"] != 3:
            parser.error("MVP cần đúng 20 evaluation queries và 3 no-relevant queries")
        if not 5 <= counts["dev_queries"] <= 10:
            parser.error("MVP cần 5–10 development queries (gồm cả dev no-relevant)")
        if counts["dev_no_relevant_queries"] < 2:
            parser.error("Development set cần ít nhất 2 no-relevant queries để chọn threshold")
        if counts["dev_queries"] - counts["dev_no_relevant_queries"] < 3:
            parser.error("Development set cần ít nhất 3 query có ảnh relevant")
    print(json.dumps({"valid": True, **counts}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
