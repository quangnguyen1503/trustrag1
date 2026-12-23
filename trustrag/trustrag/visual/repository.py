"""Adapter Qdrant. Không chứa logic Agent hay nghiệp vụ Retail."""
from datetime import datetime


def build_filter(filters):
    """Chuyển schema đã validate thành điều kiện Qdrant."""
    from qdrant_client import models

    must = []
    if filters.media_types:
        must.append(models.FieldCondition(key="media_type", match=models.MatchAny(any=filters.media_types)))
    if filters.camera_ids:
        must.append(models.FieldCondition(key="camera_id", match=models.MatchAny(any=filters.camera_ids)))
    for tag in filters.tags:
        must.append(models.FieldCondition(key="tags", match=models.MatchValue(value=tag)))
    if filters.captured_after or filters.captured_before:
        bounds = {}
        if filters.captured_after:
            bounds["gte"] = filters.captured_after
        if filters.captured_before:
            bounds["lte"] = filters.captured_before
        must.append(models.FieldCondition(key="captured_at", range=models.DatetimeRange(**bounds)))
    return models.Filter(must=must) if must else None


class QdrantVisualRepository:
    """Tìm điểm ảnh trong collection đã được pipeline indexing tạo sẵn."""

    def __init__(self, client, collection, dimension, vector_name=None):
        self.client, self.collection, self.dimension = client, collection, dimension
        self.vector_name = vector_name

    def check_dimension(self):
        """Kiểm tra collection đã tồn tại và vector đang dùng đúng số chiều."""
        info = self.client.get_collection(self.collection)
        vectors = info.config.params.vectors
        if isinstance(vectors, dict):
            if not self.vector_name or self.vector_name not in vectors:
                raise RuntimeError("Collection cần khai báo đúng TRUSTRAG_VISUAL_VECTOR_NAME.")
            actual = vectors[self.vector_name].size
        else:
            if self.vector_name:
                raise RuntimeError("Collection không có named vector đã cấu hình.")
            actual = vectors.size
        if actual != self.dimension:
            raise RuntimeError(f"Qdrant dimension={actual}, encoder dimension={self.dimension}.")

    def search(self, vector, filters, limit, score_threshold):
        """Query vector kèm metadata filter, rồi trả các point đã match."""
        if len(vector) != self.dimension:
            raise ValueError("Query vector không khớp dimension của collection.")
        result = self.client.query_points(
            collection_name=self.collection,
            query=vector,
            using=self.vector_name,
            query_filter=build_filter(filters),
            limit=limit,
            score_threshold=score_threshold,
            with_payload=True,
            with_vectors=False,
        )
        return result.points

    def upsert_image(self, point_id, vector, payload):
        """Ghi một ảnh được tải từ Visual UI vào cùng collection đang search."""
        from qdrant_client import models
        self.client.upsert(self.collection, [models.PointStruct(id=point_id, vector=vector, payload=payload)], wait=True)

    def asset_path(self, asset_id):
        """Tìm đường dẫn ảnh theo ID đã được lưu trong payload, không nhận path từ URL."""
        from qdrant_client import models
        points, _ = self.client.scroll(self.collection, scroll_filter=models.Filter(must=[
            models.FieldCondition(key="asset_id", match=models.MatchValue(value=asset_id))]),
            limit=1, with_payload=True, with_vectors=False)
        return (points[0].payload or {}).get("media_uri") if points else None
