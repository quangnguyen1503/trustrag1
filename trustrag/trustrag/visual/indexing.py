"""Lập chỉ mục ảnh từ manifest JSONL bằng đúng image tower của ClipEncoder."""
import json
import csv
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from PIL import Image
from qdrant_client import QdrantClient, models

from .encoder import ClipEncoder


def index_manifest(manifest, qdrant_path, collection="visual_images_v1", batch_size=16):
    """Encode toàn bộ ảnh trong JSONL và upsert thành các Qdrant points.

    Mỗi dòng cần `asset_id` và `path`; path tương đối được tính từ thư mục
    chứa manifest. Cùng asset_id luôn tạo cùng point ID, nên chạy lại lệnh sẽ
    cập nhật dữ liệu. Trả về số dòng đã xử lý.
    """
    # Đọc manifest một lần để kiểm tra toàn bộ danh sách trước khi tạo points.
    rows = [json.loads(line) for line in Path(manifest).read_text(encoding="utf-8").splitlines() if line.strip()]
    # Dùng đúng encoder image đã định nghĩa cho model pair của dự án.
    encoder = ClipEncoder()
    client = QdrantClient(path=qdrant_path)
    try:
        # Tạo collection lần đầu; vector phải cùng dimension và metric với encoder.
        if not client.collection_exists(collection):
            client.create_collection(collection, vectors_config=models.VectorParams(
                size=encoder.DIMENSION, distance=models.Distance.COSINE))
        for start in range(0, len(rows), batch_size):
            # Gom theo batch để không giữ toàn bộ image vectors trong RAM.
            batch = rows[start:start + batch_size]
            points = []
            for row in batch:
                # Manifest cho phép path tuyệt đối hoặc path tương đối.
                image_path = Path(row["path"])
                if not image_path.is_absolute():
                    image_path = Path(manifest).resolve().parent / image_path
                # Image encoder tạo vector trong cùng CLIP space với text encoder.
                vector = encoder.encode_image(image_path)
                asset_id = str(row["asset_id"])
                # Giữ provenance và license trong payload cùng metadata tìm kiếm.
                # Embedding vẫn là một vector toàn ảnh; các trường này chỉ mô tả asset.
                payload = {key: row[key] for key in (
                    "camera_id", "tags", "captured_at", "source_url", "license",
                    "attribution", "person_count",
                ) if key in row}
                payload["media_type"] = row.get("media_type", "image")
                payload.update(asset_id=asset_id, media_uri=str(image_path.resolve()))
                # UUID5 là deterministic: một asset_id ánh xạ vào cùng point ID.
                points.append(models.PointStruct(
                    id=str(uuid5(NAMESPACE_URL, "trustrag-visual:" + asset_id)),
                    vector=vector, payload=payload))
            # Chờ Qdrant ghi xong batch này trước khi sang batch kế tiếp.
            client.upsert(collection, points, wait=True)
    finally:
        # Đảm bảo đóng file-backed Qdrant cả khi encode/upsert phát sinh lỗi.
        client.close()
    return len(rows)


def index_person_crops(manifest, box_annotations, qdrant_path,
                       collection="visual_persons_v1", person_class_id="/m/01g317",
                       margin=0.08, batch_size=32):
    """Tạo vector cho person crops dựa trên Open Images bounding boxes.

    Mỗi point đại diện cho một vùng người, nhưng payload giữ `asset_id` của ảnh
    gốc để search có thể gom crop về ảnh. Bỏ group boxes và depictions để tránh
    gọi một vùng bao nhiều người là crop của một người. Box Open Images vẫn có
    thể thiếu người, nên cần so sánh với whole-image baseline.
    """
    rows = [json.loads(line) for line in Path(manifest).read_text(encoding="utf-8").splitlines() if line.strip()]
    by_source_id = {str(row.get("source_image_id", "")): row for row in rows if row.get("source_image_id")}
    boxes_by_image = {}
    group_boxes_skipped = 0
    depictions_skipped = 0
    # Chỉ giữ person boxes thuộc corpus 100 ảnh, bỏ phần còn lại của CSV lớn.
    with Path(box_annotations).open(encoding="utf-8-sig", newline="") as file:
        for box in csv.DictReader(file):
            image_id = box.get("ImageID", "")
            if image_id not in by_source_id or box.get("LabelName") != person_class_id:
                continue
            # IsGroupOf=1 là một bbox bao một nhóm đông người, không đại diện
            # cho một người riêng. Giữ nó sẽ làm crop gần như ảnh toàn cảnh.
            if box.get("IsGroupOf", "0").strip() == "1":
                group_boxes_skipped += 1
                continue
            # Tranh/ảnh minh họa không phải người thật trong ảnh giám sát.
            if box.get("IsDepiction", "0").strip() == "1":
                depictions_skipped += 1
                continue
            try:
                coordinates = [float(box[key]) for key in ("XMin", "YMin", "XMax", "YMax")]
            except (KeyError, ValueError):
                continue
            x_min, y_min, x_max, y_max = coordinates
            if not (0 <= x_min < x_max <= 1 and 0 <= y_min < y_max <= 1):
                continue
            boxes_by_image.setdefault(image_id, []).append(coordinates)

    encoder = ClipEncoder()
    client = QdrantClient(path=qdrant_path)
    try:
        if not client.collection_exists(collection):
            client.create_collection(collection, vectors_config=models.VectorParams(
                size=encoder.DIMENSION, distance=models.Distance.COSINE))
        pending = []
        indexed_crops = 0
        for image_id, boxes in boxes_by_image.items():
            row = by_source_id[image_id]
            image_path = Path(row["path"])
            if not image_path.is_absolute():
                image_path = Path(manifest).resolve().parent / image_path
            with Image.open(image_path) as source:
                source = source.convert("RGB")
                width, height = source.size
                for object_index, (x_min, y_min, x_max, y_max) in enumerate(boxes):
                    # Mở rộng box một chút để giữ ngữ cảnh quanh trang phục.
                    box_width, box_height = x_max - x_min, y_max - y_min
                    crop_x_min = max(0, x_min - box_width * margin)
                    crop_y_min = max(0, y_min - box_height * margin)
                    crop_x_max = min(1, x_max + box_width * margin)
                    crop_y_max = min(1, y_max + box_height * margin)
                    pixel_x_min, pixel_y_min = int(crop_x_min * width), int(crop_y_min * height)
                    pixel_x_max = max(pixel_x_min + 1, int(crop_x_max * width))
                    pixel_y_max = max(pixel_y_min + 1, int(crop_y_max * height))
                    crop = source.crop((pixel_x_min, pixel_y_min, pixel_x_max, pixel_y_max))
                    asset_id = str(row["asset_id"])
                    object_id = f"{asset_id}:person:{object_index}"
                    payload = {
                        "asset_id": asset_id,
                        "object_id": object_id,
                        "object_type": "person",
                        "granularity": "person",
                        "bbox": [x_min, y_min, x_max, y_max],
                        "media_type": "image",
                        "media_uri": str(image_path.resolve()),
                        **{key: row[key] for key in (
                            "source_url", "license", "attribution", "person_count",
                            "camera_id", "tags", "captured_at",
                        ) if key in row},
                    }
                    pending.append(models.PointStruct(
                        id=str(uuid5(NAMESPACE_URL, "trustrag-visual-person:" + object_id)),
                        vector=encoder.encode_pil_image(crop), payload=payload,
                    ))
                    indexed_crops += 1
                    if len(pending) >= batch_size:
                        client.upsert(collection, pending, wait=True)
                        pending.clear()
        if pending:
            client.upsert(collection, pending, wait=True)
    finally:
        client.close()
    return {
        "images_with_individual_person_boxes": len(boxes_by_image),
        "person_crops_indexed": indexed_crops,
        "group_boxes_skipped": group_boxes_skipped,
        "depictions_skipped": depictions_skipped,
    }
