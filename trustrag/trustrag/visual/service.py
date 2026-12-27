"""Điều phối encode query và vector search."""
from uuid import uuid4, uuid5, NAMESPACE_URL
from threading import Lock

from .schemas import VisualHit, VisualSearchResponse


class VisualSearchService:
    def __init__(self, encoder, repository, model_id, person_repository=None):
        """Nhận các dependency để service không tự tạo model/database.

        `encoder` tạo text/image vector, `repository` nói chuyện với Qdrant,
        `model_id` được trả về để lưu dấu model đã dùng trong response.
        `person_repository` trỏ sang collection crop thử nghiệm. Lock tuần tự
        hóa inference và truy cập embedded Qdrant trong process.
        """
        self.encoder, self.repository, self.model_id = encoder, repository, model_id
        self.person_repository = person_repository
        self.lock = Lock()

    async def search(self, request):
        """Encode prompt, tìm candidates rồi dựng response cho API/UI.

        Hàm đồng bộ `_retrieve` chạy trong worker thread để inference CPU không
        chặn event loop của FastAPI. Payload thiếu asset_id sẽ bị bỏ qua vì UI
        cần ID ổn định để tải ảnh.
        """
        import asyncio
        vector, ranked_points = await asyncio.to_thread(self._retrieve, request)
        hits = []
        seen_assets = set()
        for point, result_granularity in ranked_points:
            payload = point.payload or {}
            asset_id = payload.get("asset_id")
            if not asset_id:
                continue
            asset_id = str(asset_id)
            # Person collection có thể có nhiều crop của một ảnh. Qdrant trả
            # score giảm dần; giữ crop đầu tiên (score cao nhất) cho mỗi ảnh gốc.
            if result_granularity in {"person", "hybrid"} and asset_id in seen_assets:
                continue
            seen_assets.add(asset_id)
            hits.append(VisualHit(
                asset_id=asset_id, point_id=str(point.id),
                media_type=payload.get("media_type", "image"), score=float(point.score),
                media_uri=f"/visual/assets/{asset_id}", thumbnail_uri=f"/visual/assets/{asset_id}",
                captured_at=_parse_datetime(payload.get("captured_at")),
                # Hybrid trả nguồn thực tế của hit: crop người hay fallback ảnh gốc.
                granularity=("person" if payload.get("object_id") else "image")
                if request.granularity == "hybrid" else result_granularity,
                object_id=payload.get("object_id"), bbox=payload.get("bbox"),
                metadata={key: payload[key] for key in (
                    "camera_id", "tags", "width", "height", "source_url", "license",
                    "attribution", "person_count",
                ) if key in payload},
            ))
            if len(hits) >= request.top_k:
                break
        return VisualSearchResponse(request_id=uuid4().hex, model_id=self.model_id, results=hits)

    def _retrieve(self, request):
        """Phần blocking: text embedding trước, Qdrant search sau.

        Cùng một lock được dùng ở upload để tránh hai inference hoặc thao tác
        embedded database chạy đồng thời trong process này.
        """
        # Model inference và local Qdrant được tuần tự hóa cho an toàn khi có nhiều request.
        with self.lock:
            vector = self.encoder.encode_text(request.query)
            if request.granularity in {"person", "hybrid"}:
                if self.person_repository is None:
                    raise RuntimeError("Chưa cấu hình person-crop collection.")
                # Lấy dư crop vì nhiều crop có thể cùng thuộc một ảnh gốc.
                crop_limit = min(1000, request.top_k * 20)
                crop_points = self.person_repository.search(
                    vector, request.filters, crop_limit, request.score_threshold
                )
                if request.granularity == "person":
                    return vector, [(point, "person") for point in crop_points]

                # Hybrid tìm thêm toàn ảnh để ảnh thiếu person bbox vẫn có cơ hội
                # xuất hiện. Với mỗi asset, giữ vector có score cao nhất.
                image_points = self.repository.search(
                    vector, request.filters, min(1000, request.top_k * 20), request.score_threshold
                )
                best_by_asset = {}
                merged_points = [(point, "person") for point in crop_points]
                merged_points.extend((point, "image") for point in image_points)
                for point, source in merged_points:
                    payload = point.payload or {}
                    asset_id = payload.get("asset_id")
                    if not asset_id:
                        continue
                    previous = best_by_asset.get(str(asset_id))
                    if previous is None or float(point.score) > float(previous[0].score):
                        best_by_asset[str(asset_id)] = (point, source)
                ranked = sorted(best_by_asset.values(), key=lambda item: float(item[0].score), reverse=True)
                return vector, ranked[:request.top_k]

            points = self.repository.search(vector, request.filters, request.top_k, request.score_threshold)
            return vector, [(point, "image") for point in points]

    def upload_image(self, asset_id, image_path, metadata):
        """Encode một ảnh mới và ghi point cùng metadata vào Qdrant.

        UUID5 tạo point ID xác định từ asset_id: index lại cùng asset sẽ cập
        nhật point cũ. Payload giữ đường dẫn ảnh để API có thể phục vụ thumbnail.
        """
        with self.lock:
            vector = self.encoder.encode_image(image_path)
            point_id = str(uuid5(NAMESPACE_URL, "trustrag-visual:" + asset_id))
            payload = {**metadata, "asset_id": asset_id, "media_type": "image", "media_uri": str(image_path)}
            self.repository.upsert_image(point_id, vector, payload)
            return point_id

    def asset_path(self, asset_id):
        """Ủy quyền repository tìm file được lưu cho asset ID này."""
        return self.repository.asset_path(asset_id)


def _parse_datetime(value):
    """Chuẩn hóa hậu tố UTC `Z` để Pydantic parse timestamp nhất quán."""
    if not value:
        return None
    if isinstance(value, str):
        return value.replace("Z", "+00:00")
    return value
