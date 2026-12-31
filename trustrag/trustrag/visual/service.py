"""Điều phối encode query và vector search."""
from uuid import uuid4, uuid5, NAMESPACE_URL
from threading import Lock
from collections import defaultdict
import logging

from .schemas import VisualHit, VisualSearchResponse
from .shirt_color import matching_crops, shirt_color
from .vlm import LocalVLM, MODEL_ID, REVISION
from .fusion import rank_vlm
from .adaptive import route
from .learned import learned_route


class RerankUnavailable(RuntimeError):
    """Thiếu dữ liệu để thực hiện rerank theo yêu cầu."""


class VisualSearchService:
    def __init__(self, encoder, repository, model_id, person_repository=None, vlm=None):
        """Nhận các dependency để service không tự tạo model/database.

        `encoder` tạo text/image vector, `repository` nói chuyện với Qdrant,
        `model_id` được trả về để lưu dấu model đã dùng trong response.
        `person_repository` trỏ sang collection crop thử nghiệm. Lock tuần tự
        hóa inference và truy cập embedded Qdrant trong process.
        """
        self.encoder, self.repository, self.model_id = encoder, repository, model_id
        self.person_repository = person_repository
        self.vlm = vlm or LocalVLM()
        self.lock = Lock()

    async def search(self, request):
        """Encode prompt, tìm candidates rồi dựng response cho API/UI.

        Hàm đồng bộ `_retrieve` chạy trong worker thread để inference CPU không
        chặn event loop của FastAPI. Payload thiếu asset_id sẽ bị bỏ qua vì UI
        cần ID ổn định để tải ảnh.
        """
        import asyncio
        color = shirt_color(request.query) if request.verify_shirt_color else None
        ranked_points = await asyncio.to_thread(self._retrieve, request, color)
        scored = 0
        routing = None
        if request.vlm_rerank:
            # Dùng chung một danh sách đã loại trùng để tính khoảng cách và chấm ảnh.
            candidates = self._unique_candidates(ranked_points, request.vlm_candidates)
            if request.adaptive:
                scores = [item[2]["score"] for item in candidates]
                if request.learned_router:
                    try:
                        routing = learned_route(scores, request.query, request.vlm_min_score)
                    except (OSError, ValueError, KeyError) as exc:
                        raise RerankUnavailable("Kiểm tra router_weights.json hoặc huấn luyện lại router.") from exc
                else:
                    routing = route(scores, request.top_k, request.vlm_weight, request.vlm_min_score)
                candidates = candidates[:routing.budget]
            if candidates:
                # Qdrant đã nhả lock. Nhánh bỏ qua không tải trọng số Qwen.
                ranked_points, scored = await asyncio.to_thread(self._rerank_vlm, request, candidates)
        hits = []
        seen_assets = set()
        for point, result_granularity, details in ranked_points:
            payload = point.payload or {}
            asset_id = payload.get("asset_id")
            if not asset_id:
                continue
            asset_id = str(asset_id)
            # Person collection có thể có nhiều crop của một ảnh. Qdrant trả
            # score giảm dần; giữ crop đầu tiên (score cao nhất) cho mỗi ảnh gốc.
            if asset_id in seen_assets:
                continue
            seen_assets.add(asset_id)
            hits.append(VisualHit(
                asset_id=asset_id, point_id=str(point.id),
                media_type=payload.get("media_type", "image"), **details,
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
            vlm_model=f"{MODEL_ID}@{REVISION}" if request.vlm_rerank else None,
            vlm_max_pixels=request.vlm_max_pixels if request.vlm_rerank else None,
            vlm_weight=request.vlm_weight if request.vlm_rerank else None,
            vlm_min_score=request.vlm_min_score,
            vlm_scored=scored,
            routing=routing,
            shirt_color=color,
            rerank_weight=request.rerank_weight if request.rerank else None,
            person_collection=self.person_repository.collection if request.rerank else None,
            ranking_method=(
                "vlm_fusion" if request.vlm_rerank and (not routing or scored) and request.vlm_weight < 1
                else "qwen3_vl" if request.vlm_rerank and (not routing or scored)
                else "clip_crop_max" if request.rerank and request.rerank_weight == 1
                else "clip_crop_boost" if request.rerank and request.rerank_weight > 0
                else "cosine"
            ),
            results=hits,
        )

    @staticmethod
    def _unique_candidates(ranked_points, limit):
        """Giữ bản có điểm cao nhất của từng ảnh theo thứ tự retrieval."""
        candidates = {}
        for point, source, details in ranked_points:
            asset_id = (point.payload or {}).get("asset_id")
            if asset_id:
                candidates.setdefault(asset_id, (point, source, details))
            if len(candidates) == limit:
                break
        return list(candidates.values())

    def _rerank_vlm(self, request, ordered):
        """Chấm từng ảnh gốc một lần. Giữ hạng cũ để giải thích việc đổi hạng."""
        try:
            paths = [point.payload["media_uri"] for point, _, _ in ordered]
            scores = self.vlm.score_pairs(request.query, paths, max_pixels=request.vlm_max_pixels)
        except Exception as exc:
            logging.getLogger(__name__).exception("Không chấm được cặp query và ảnh bằng VLM")
            raise RerankUnavailable(
                "Không chạy được VLM local. Kiểm tra file ảnh, trọng số và log Visual API."
            ) from exc
        results = []
        retrieval = [entry[2]["score"] for entry in ordered]
        for index, score in rank_vlm(retrieval, scores, request.vlm_weight, request.vlm_min_score):
            point, source, details = ordered[index]
            results.append((point, source, {
                **details, "retrieval_rank": index + 1, "retrieval_score": details["score"],
                "score": score, "vlm_score": scores[index],
            }))
        return results, len(scores)

    def _retrieve(self, request, color):
        """Phần blocking: text embedding trước, Qdrant search sau.

        Cùng một lock được dùng ở upload để tránh hai inference hoặc thao tác
        embedded database chạy đồng thời trong process này.
        """
        # Model inference và local Qdrant được tuần tự hóa cho an toàn khi có nhiều request.
        with self.lock:
            vector = self.encoder.encode_text(request.query)
            if request.rerank:
                if self.person_repository is None or not self.person_repository.has_points():
                    raise RerankUnavailable("Collection crop rỗng. Kiểm tra TRUSTRAG_VISUAL_PERSON_COLLECTION.")

                # Bước 1: CLIP toàn ảnh tìm rộng một danh sách ứng viên.
                # UI top_k=5 sẽ lấy tối đa 50 ứng viên để bước sau có chỗ đổi hạng.
                candidate_limit = 50
                image_candidates = self.repository.search(
                    vector, request.filters, candidate_limit, request.score_threshold
                )
                candidate_asset_ids = list(dict.fromkeys(
                    str((point.payload or {}).get("asset_id"))
                    for point in image_candidates
                    if (point.payload or {}).get("asset_id")
                ))
                if not candidate_asset_ids:
                    return []

                # Bước 2: chấm crop người nhưng chỉ trong các ảnh ứng viên này.
                # Dùng cùng CLIP text/image space; không tải thêm model weights.
                crop_points = self.person_repository.search(
                    vector,
                    request.filters,
                    limit=5000,
                    score_threshold=-1.0,
                    asset_ids=candidate_asset_ids,
                )
                crops_by_asset = defaultdict(list)
                for crop in crop_points:
                    asset_id = str((crop.payload or {}).get("asset_id", ""))
                    if asset_id:
                        crops_by_asset[asset_id].append(crop)

                # Bước 3: chỉ tăng điểm khi crop khớp hơn ảnh toàn khung.
                # Weight 0 giữ baseline; weight 1 bằng max(image, crop) cũ.
                # Cách này giữ nguyên thứ hạng baseline khi weight=0 và cho phép
                # đánh giá mức crop boost trung gian thay vì chỉ bật/tắt cực đoan.
                rescored = []
                for point in image_candidates:
                    payload = point.payload or {}
                    if not payload.get("asset_id"):
                        continue
                    crops = crops_by_asset[str(payload["asset_id"])]
                    source = None
                    if color:
                        # Chỉ crop có màu áo phù hợp mới được đóng góp điểm.
                        try:
                            crops = matching_crops(payload["media_uri"], crops, color)
                        except (OSError, KeyError, TypeError) as exc:
                            raise RerankUnavailable("Không đọc được ảnh gốc để kiểm tra màu áo.") from exc
                        if crops is None:
                            continue
                        source = "torso" if crops else "image"
                    image_score = float(point.score)
                    crop_score = max((float(crop.score) for crop in crops), default=None)
                    crop_boost = max(0.0, crop_score - image_score) if crop_score is not None else 0.0
                    score = image_score + request.rerank_weight * crop_boost
                    rescored.append((point, "image", dict(
                        score=score, image_score=image_score, crop_score=crop_score, color_source=source,
                    )))
                rescored.sort(key=lambda item: item[2]["score"], reverse=True)
                return rescored

            if request.granularity in {"person", "hybrid"}:
                if self.person_repository is None:
                    raise RuntimeError("Chưa cấu hình person-crop collection.")
                # Lấy dư crop vì nhiều crop có thể cùng thuộc một ảnh gốc.
                crop_limit = min(1000, request.top_k * 20)
                crop_points = self.person_repository.search(
                    vector, request.filters, crop_limit, request.score_threshold
                )
                if request.granularity == "person":
                    return [(point, "person", {"score": point.score}) for point in crop_points]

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
                    extra_crop_points.append((point, "hybrid", {"score": point.score}))
                    if len(image_points) + len(extra_crop_points) >= request.top_k:
                        break
                return [(point, "hybrid", {"score": point.score}) for point in image_points] + extra_crop_points

            limit = request.vlm_candidates if request.vlm_rerank else request.top_k
            points = self.repository.search(vector, request.filters, limit, request.score_threshold)
            return [(point, "image", {"score": point.score}) for point in points]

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
