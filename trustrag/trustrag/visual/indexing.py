"""Lập chỉ mục ảnh từ manifest JSONL bằng đúng image tower của ClipEncoder."""
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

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
