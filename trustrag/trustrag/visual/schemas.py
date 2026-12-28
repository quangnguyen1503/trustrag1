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
        return self


class VisualHit(BaseModel):
    """Một ảnh được tìm thấy. Score là similarity thô, không phải xác suất."""
    asset_id: str
    point_id: str
    media_type: str = "image"
    score: float
    media_uri: str | None = None
    thumbnail_uri: str | None = None
    captured_at: datetime | None = None
    granularity: Literal["image", "person"] = "image"
    object_id: str | None = None
    bbox: list[float] | None = None
    metadata: dict = Field(default_factory=dict)


class VisualSearchResponse(BaseModel):
    """Response API có request ID để truy vết và model ID để tái lập kết quả."""
    request_id: str
    model_id: str
    ranking_method: Literal["cosine", "clip_crop_boost", "clip_crop_max"] = "cosine"
    results: list[VisualHit]
