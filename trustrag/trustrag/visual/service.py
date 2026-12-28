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
        for result in ranked_points:
            point, result_granularity = result[:2]
            # Khi rerank bật, score_override là cosine cao nhất giữa query với
            # ảnh toàn khung hoặc crop người của ảnh đó.
            score = result[2] if len(result) > 2 else point.score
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
                media_type=payload.get("media_type", "image"), score=float(score),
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
        return VisualSearchResponse(
            request_id=uuid4().hex,
            model_id=self.model_id,
            ranking_method=(
                "clip_crop_max" if request.rerank and request.rerank_weight == 1
                else "clip_crop_boost" if request.rerank and request.rerank_weight > 0
                else "cosine"
            ),
            results=hits,
        )

    def _retrieve(self, request):
        """Phần blocking: text embedding trước, Qdrant search sau.

        Cùng một lock được dùng ở upload để tránh hai inference hoặc thao tác
        embedded database chạy đồng thời trong process này.
        """
        # Model inference và local Qdrant được tuần tự hóa cho an toàn khi có nhiều request.
        with self.lock:
            vector = self.encoder.encode_text(request.query)
            if request.rerank:
                if self.person_repository is None:
                    raise RuntimeError("Muốn rerank cần collection crop người đã được index.")

                # Bước 1: CLIP toàn ảnh tìm rộng một danh sách ứng viên.
                # UI top_k=5 sẽ lấy tối đa 50 ứng viên để bước sau có chỗ đổi hạng.
                candidate_limit = min(50, max(request.top_k, request.top_k * 10))
                image_candidates = self.repository.search(
                    vector, request.filters, candidate_limit, request.score_threshold
                )
                candidate_asset_ids = list(dict.fromkeys(
                    str((point.payload or {}).get("asset_id"))
                    for point in image_candidates
                    if (point.payload or {}).get("asset_id")
                ))
                if not candidate_asset_ids:
                    return vector, []

                # Bước 2: chấm crop người nhưng chỉ trong các ảnh ứng viên này.
                # Dùng cùng CLIP text/image space; không tải thêm model weights.
                crop_points = self.person_repository.search(
                    vector,
                    request.filters,
                    limit=5000,
                    score_threshold=-1.0,
                    asset_ids=candidate_asset_ids,
                )
                best_crop_score = {}
                for crop in crop_points:
                    asset_id = str((crop.payload or {}).get("asset_id", ""))
                    if asset_id:
                        best_crop_score[asset_id] = max(
                            best_crop_score.get(asset_id, -1.0), float(crop.score)
                        )

                # Bước 3: chỉ tăng điểm khi crop khớp hơn ảnh toàn khung.
                # Weight 0 giữ baseline; weight 1 bằng max(image, crop) cũ.
                # Cách này giữ nguyên thứ hạng baseline khi weight=0 và cho phép
                # đánh giá mức crop boost trung gian thay vì chỉ bật/tắt cực đoan.
                rescored = []
                for point in image_candidates:
                    asset_id = str((point.payload or {}).get("asset_id", ""))
                    image_score = float(point.score)
                    crop_score = best_crop_score.get(asset_id, image_score)
                    crop_boost = max(0.0, crop_score - image_score)
                    score = image_score + request.rerank_weight * crop_boost
                    rescored.append((point, "image", score))
                rescored.sort(key=lambda item: item[2], reverse=True)
                return vector, rescored[:request.top_k]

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

                # Hybrid lấy Top-K toàn ảnh làm thứ tự nền ổn định. Điểm cosine
                # giữa crop và ảnh toàn cảnh có phân bố khác nhau, vì vậy không
                # so trực tiếp hai score để đảo thứ hạng.
                image_points = self.repository.search(
                    vector, request.filters, request.top_k, request.score_threshold
                )
                # Chỉ dùng crop để bổ sung ảnh mới nếu baseline trả ít hơn K.
                # Nhờ vậy hybrid không thể làm rơi/hạ hạng kết quả baseline.
                image_asset_ids = {
                    str((point.payload or {}).get("asset_id"))
                    for point in image_points
                    if (point.payload or {}).get("asset_id")
                }
                extra_crop_points = []
                crop_asset_ids = set()
                for point in crop_points:
                    payload = point.payload or {}
                    asset_id = payload.get("asset_id")
                    if not asset_id or str(asset_id) in image_asset_ids or str(asset_id) in crop_asset_ids:
                        continue
                    crop_asset_ids.add(str(asset_id))
                    extra_crop_points.append((point, "hybrid"))
                    if len(image_points) + len(extra_crop_points) >= request.top_k:
                        break
                return vector, ([(point, "hybrid") for point in image_points] + extra_crop_points)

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
