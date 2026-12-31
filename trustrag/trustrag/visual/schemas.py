"""Data contract của endpoint tìm kiếm hình ảnh."""
from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class VisualFilters(BaseModel):
    """Các điều kiện lọc metadata mà API công khai chấp nhận.

    Pydantic từ chối field lạ để client không vô tình gửi filter chưa hỗ trợ.
    Camera/media type là danh sách lựa chọn; mỗi tag được yêu cầu bắt buộc.
    """
    model_config = ConfigDict(extra="forbid")
    media_types: list[str] = Field(default_factory=list, max_length=5)
    # Giới hạn corpus trước khi lấy ứng viên, không để ảnh ngoài bộ đo chiếm chỗ.
    asset_ids: list[str] | None = Field(default=None, min_length=1, max_length=10000)
    camera_ids: list[str] = Field(default_factory=list, max_length=50)
    tags: list[str] = Field(default_factory=list, max_length=50)
    captured_after: datetime | None = None
    captured_before: datetime | None = None

    @field_validator("captured_after", "captured_before")
    @classmethod
    def require_timezone(cls, value):
        """Timestamp phải có timezone để tránh so sánh giờ địa phương không rõ."""
        if value is not None and value.tzinfo is None:
            raise ValueError("Thời gian cần có timezone, ví dụ hậu tố Z.")
        return value

    @model_validator(mode="after")
    def ordered_range(self):
        """Đảm bảo khoảng thời gian không bị đảo ngược sau khi parse request."""
        if self.captured_after and self.captured_before and self.captured_after > self.captured_before:
            raise ValueError("captured_after phải trước captured_before.")
        return self


class VisualSearchRequest(BaseModel):
    """Dữ liệu đầu vào của endpoint tìm kiếm.

    `query` là mô tả tiếng Việt; `top_k` giới hạn số ảnh tối đa; threshold
    loại các cosine score thấp; `filters` giới hạn tập point trước khi xếp hạng.
    """
    model_config = ConfigDict(extra="forbid")
    query: Annotated[str, Field(min_length=1, max_length=500)]
    top_k: Annotated[int, Field(ge=1, le=50)] = 10
    # Giá trị đầu để UI loại các kết quả rất xa, cần tune bằng dữ liệu đã gán nhãn.
    score_threshold: Annotated[float, Field(ge=-1, le=1)] = 0.24
    # image là baseline; person là crop thuần; hybrid thêm fallback toàn ảnh.
    granularity: Literal["image", "person", "hybrid"] = "image"
    # Rerank lấy ứng viên toàn ảnh trước, rồi dùng điểm crop người tốt nhất để xếp lại.
    rerank: bool = False
    # 0 giữ nguyên điểm baseline; 1 tương đương crop-max reranker hiện tại.
    rerank_weight: Annotated[float, Field(ge=0, le=1)] = 0.75
    verify_shirt_color: bool = False
    # VLM có thể chạy sau CLIP toàn ảnh hoặc sau cả hai bước crop và lọc màu.
    vlm_rerank: bool = False
    # Tùy chọn riêng để client hiện tại vẫn luôn chấm khi bật VLM.
    adaptive: bool = False
    learned_router: bool = False
    vlm_candidates: int = Field(default=10, ge=1, le=50)
    # Giới hạn tổng pixel, giữ nguyên tỷ lệ ảnh. Mặc định giữ cấu hình cũ.
    vlm_max_pixels: Literal[65536, 131072] = 65536
    vlm_weight: float = Field(default=1.0, ge=0, le=1)
    vlm_min_score: float | None = Field(default=None, ge=0, le=1)
    filters: VisualFilters = Field(default_factory=VisualFilters)

    @field_validator("query")
    @classmethod
    def non_blank_query(cls, value):
        """Loại khoảng trắng thừa và từ chối câu rỗng trước khi gọi model."""
        value = value.strip()
        if not value:
            raise ValueError("query không được chỉ chứa khoảng trắng.")
        return value

    @model_validator(mode="after")
    def rerank_uses_image_candidates(self):
        """Crop-aware rerank hiện chỉ sắp lại ứng viên lấy từ collection toàn ảnh."""
        if self.rerank and self.granularity != "image":
            raise ValueError("Rerank hiện cần granularity='image' để có baseline ứng viên.")
        if self.verify_shirt_color and not self.rerank:
            raise ValueError("Cần bật rerank để kiểm tra màu áo.")
        if self.vlm_rerank and (self.granularity != "image" or self.vlm_candidates < self.top_k):
            raise ValueError("VLM cần chế độ toàn ảnh và số ứng viên ít nhất bằng Top-K.")
        if self.vlm_min_score is not None and not self.vlm_rerank:
            raise ValueError("Cần bật VLM để đặt ngưỡng VLM.")
        if self.adaptive and not self.vlm_rerank:
            raise ValueError("Chế độ tự động cần bật VLM.")
        if self.learned_router and not (self.adaptive and self.top_k == 5 and self.vlm_candidates == 10
                and self.rerank and self.verify_shirt_color and self.rerank_weight == 0.75
                and self.score_threshold == 0.22 and self.vlm_max_pixels == 131072 and self.vlm_weight == 1):
            raise ValueError("Router học cần tự động, K=5, 10 ứng viên, crop 0.75, màu, cosine 0.22, Qwen 131072 và trọng số 1.")
        return self


class VisualHit(BaseModel):
    """Score dùng để xếp hạng. Khi rerank, trả thêm hai cosine gốc để đối chiếu."""
    asset_id: str
    point_id: str
    media_type: str = "image"
    score: float
    retrieval_score: float | None = None
    retrieval_rank: int | None = None
    vlm_score: float | None = None
    image_score: float | None = None
    crop_score: float | None = None
    color_source: Literal["torso", "image"] | None = None
    media_uri: str | None = None
    thumbnail_uri: str | None = None
    captured_at: datetime | None = None
    granularity: Literal["image", "person"] = "image"
    object_id: str | None = None
    bbox: list[float] | None = None
    metadata: dict = Field(default_factory=dict)


class RoutingDecision(BaseModel):
    """Thông tin quan sát được trước khi gọi Qwen. Không chứa nhãn Ground Truth."""
    policy: Literal["margin_v1", "logistic_v1"] = "margin_v1"
    model_hash: str | None = None
    reason: Literal["empty", "required_filter", "zero_weight", "close_cutoff",
                    "close_lead", "separated", "single", "learned_skip", "learned_head", "learned_all"]
    lead_gap: float | None
    cutoff_gap: float | None
    available: int
    budget: int


class VisualSearchResponse(BaseModel):
    """Response API có request ID để truy vết và model ID để tái lập kết quả."""
    request_id: str
    model_id: str
    ranking_method: Literal["cosine", "clip_crop_boost", "clip_crop_max", "qwen3_vl", "vlm_fusion"] = "cosine"
    vlm_model: str | None = None
    vlm_max_pixels: int | None = None
    vlm_weight: float | None = None
    vlm_min_score: float | None = None
    vlm_scored: int = 0
    routing: RoutingDecision | None = None
    shirt_color: str | None = None
    rerank_weight: float | None = None
    person_collection: str | None = None
    results: list[VisualHit]
