"""Lập chỉ mục ảnh từ manifest JSONL bằng đúng image tower của ClipEncoder."""
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient, models

from .encoder import ClipEncoder


def index_manifest(manifest, qdrant_path, collection="visual_images_v1", batch_size=16):
    """Mỗi dòng manifest là một ảnh; chạy lại sẽ upsert ổn định theo asset_id."""
    rows = [json.loads(line) for line in Path(manifest).read_text(encoding="utf-8").splitlines() if line.strip()]
    encoder = ClipEncoder()
    client = QdrantClient(path=qdrant_path)
    try:
        if not client.collection_exists(collection):
            client.create_collection(collection, vectors_config=models.VectorParams(
                size=encoder.DIMENSION, distance=models.Distance.COSINE))
        for start in range(0, len(rows), batch_size):
            batch = rows[start:start + batch_size]
            points = []
            for row in batch:
                image_path = Path(row["path"])
                if not image_path.is_absolute():
                    image_path = Path(manifest).resolve().parent / image_path
                vector = encoder.encode_image(image_path)
                asset_id = str(row["asset_id"])
                payload = {key: row[key] for key in ("camera_id", "tags", "captured_at") if key in row}
                payload["media_type"] = row.get("media_type", "image")
                payload.update(asset_id=asset_id, media_uri=str(image_path.resolve()))
                points.append(models.PointStruct(
                    id=str(uuid5(NAMESPACE_URL, "trustrag-visual:" + asset_id)),
                    vector=vector, payload=payload))
            client.upsert(collection, points, wait=True)
    finally:
        client.close()
    return len(rows)
