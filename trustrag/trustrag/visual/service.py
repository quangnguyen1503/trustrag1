"""Điều phối encode query và vector search."""
from uuid import uuid4, uuid5, NAMESPACE_URL
from threading import Lock

from .schemas import VisualHit, VisualSearchResponse


class VisualSearchService:
    def __init__(self, encoder, repository, model_id):
        self.encoder, self.repository, self.model_id = encoder, repository, model_id
        self.lock = Lock()

    async def search(self, request):
        """Chạy encoder và Qdrant local ngoài event loop để API vẫn phản hồi."""
        import asyncio
        vector, points = await asyncio.to_thread(self._retrieve, request)
        hits = []
        for point in points:
            payload = point.payload or {}
            asset_id = payload.get("asset_id")
            if not asset_id:
                continue
            hits.append(VisualHit(
                asset_id=str(asset_id), point_id=str(point.id),
                media_type=payload.get("media_type", "image"), score=float(point.score),
                media_uri=f"/visual/assets/{asset_id}", thumbnail_uri=f"/visual/assets/{asset_id}",
                captured_at=_parse_datetime(payload.get("captured_at")),
                metadata={key: payload[key] for key in ("camera_id", "tags", "width", "height") if key in payload},
            ))
        return VisualSearchResponse(request_id=uuid4().hex, model_id=self.model_id, results=hits)

    def _retrieve(self, request):
        # Model inference và local Qdrant được tuần tự hóa cho an toàn khi có nhiều request.
        with self.lock:
            vector = self.encoder.encode_text(request.query)
            return vector, self.repository.search(vector, request.filters, request.top_k, request.score_threshold)

    def upload_image(self, asset_id, image_path, metadata):
        """Encode rồi upsert ảnh trong cùng lock với text query để an toàn trên CPU."""
        with self.lock:
            vector = self.encoder.encode_image(image_path)
            point_id = str(uuid5(NAMESPACE_URL, "trustrag-visual:" + asset_id))
            payload = {**metadata, "asset_id": asset_id, "media_type": "image", "media_uri": str(image_path)}
            self.repository.upsert_image(point_id, vector, payload)
            return point_id

    def asset_path(self, asset_id):
        return self.repository.asset_path(asset_id)


def _parse_datetime(value):
    if not value:
        return None
    if isinstance(value, str):
        return value.replace("Z", "+00:00")
    return value
