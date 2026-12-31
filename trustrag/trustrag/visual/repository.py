"""Adapter Qdrant. Không chứa logic Agent hay nghiệp vụ Retail."""
from datetime import datetime


def build_filter(filters, asset_ids=None):
    """Chuyển filter Pydantic thành Qdrant filter.

    Các điều kiện trong `must` được kết hợp bằng AND. Nhiều camera ID nằm
    trong cùng MatchAny nghĩa là camera khớp một trong các ID. Mỗi tag lại
    tạo một điều kiện riêng, nên ảnh phải có đủ tất cả tags được hỏi.
    """
    from qdrant_client import models

    must = []
    if filters.media_types:
        must.append(models.FieldCondition(key="media_type", match=models.MatchAny(any=filters.media_types)))
    # Tập đã gán nhãn và tập ứng viên là hai giới hạn độc lập, kết hợp bằng AND.
    for ids in (filters.asset_ids, asset_ids):
        if ids is not None:
            must.append(models.FieldCondition(key="asset_id", match=models.MatchAny(any=ids)))
    if filters.camera_ids:
        must.append(models.FieldCondition(key="camera_id", match=models.MatchAny(any=filters.camera_ids)))
    for tag in filters.tags:
        must.append(models.FieldCondition(key="tags", match=models.MatchValue(value=tag)))
    if filters.captured_after or filters.captured_before:
        # Chỉ tạo các biên thời gian mà request đã cung cấp.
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
        """Giữ client và contract vector của một Qdrant collection.

        `vector_name` chỉ dùng khi collection có named vectors; collection
        thường chỉ có một vector thì để None.
        """
        self.client, self.collection, self.dimension = client, collection, dimension
        self.vector_name = vector_name

    def check_dimension(self):
        """Đọc cấu hình collection và xác nhận model pair khớp dimension.

        Nếu Qdrant dùng named vector, kiểm tra đúng tên vector được cấu hình.
        Sai dimension sẽ làm cosine search không hợp lệ nên báo lỗi lúc startup.
        """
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

    def has_points(self):
        """Phát hiện cấu hình nhầm collection rỗng trước khi đo rerank."""
        return self.client.count(collection_name=self.collection, exact=True).count > 0

    def search(self, vector, filters, limit, score_threshold, asset_ids=None):
        """Tìm ảnh gần vector câu hỏi nhất trong Qdrant.

        Qdrant áp dụng metadata filter, lấy tối đa `limit` point đủ threshold,
        rồi trả payload để service chuyển thành response. Vector gốc không tải về.
        """
        if len(vector) != self.dimension:
            raise ValueError("Query vector không khớp dimension của collection.")
        result = self.client.query_points(
            collection_name=self.collection,
            query=vector,
            using=self.vector_name,
            query_filter=build_filter(filters, asset_ids),
            limit=limit,
            score_threshold=score_threshold,
            with_payload=True,
            with_vectors=False,
        )
        return result.points

    def upsert_image(self, point_id, vector, payload):
        """Ghi hoặc cập nhật một ảnh vào collection đang được tìm kiếm.

        Upsert cho phép chạy lại cùng point ID để cập nhật vector/metadata,
        không tạo point trùng cho cùng một asset.
        """
        from qdrant_client import models
        self.client.upsert(self.collection, [models.PointStruct(id=point_id, vector=vector, payload=payload)], wait=True)

    def asset_path(self, asset_id):
        """Tìm file ảnh từ `asset_id` đã index để endpoint phục vụ ảnh.

        Client chỉ truyền ID; server tự đọc path trong Qdrant, tránh cho client
        yêu cầu server mở một đường dẫn filesystem tùy ý.
        """
        from qdrant_client import models
        points, _ = self.client.scroll(self.collection, scroll_filter=models.Filter(must=[
            models.FieldCondition(key="asset_id", match=models.MatchValue(value=asset_id))]),
            limit=1, with_payload=True, with_vectors=False)
        return (points[0].payload or {}).get("media_uri") if points else None
