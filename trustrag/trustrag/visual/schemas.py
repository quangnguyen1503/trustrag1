"""Data contract của endpoint tìm kiếm hình ảnh."""
from datetime import datetime, timezone
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class VisualFilters(BaseModel):
    """Chỉ nhận filter metadata công khai; tenant/ACL phải do server thêm."""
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
        if self.captured_after and self.captured_before and self.captured_after > self.captured_before:
            raise ValueError("captured_after phải trước captured_before.")
        return self


class VisualSearchRequest(BaseModel):
    """Yêu cầu tìm ảnh. Tối đa 50 kết quả trong MVP."""
    model_config = ConfigDict(extra="forbid")
    query: Annotated[str, Field(min_length=1, max_length=500)]
    top_k: Annotated[int, Field(ge=1, le=50)] = 10
    # Giá trị đầu để UI loại các kết quả rất xa, cần tune bằng dữ liệu đã gán nhãn.
    score_threshold: Annotated[float, Field(ge=-1, le=1)] = 0.24
    filters: VisualFilters = Field(default_factory=VisualFilters)

    @field_validator("query")
    @classmethod
    def non_blank_query(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("query không được chỉ chứa khoảng trắng.")
        return value


class VisualHit(BaseModel):
    """Một ảnh được tìm thấy. Score là similarity thô, không phải xác suất."""
    asset_id: str
    point_id: str
    media_type: str = "image"
    score: float
    media_uri: str | None = None
    thumbnail_uri: str | None = None
    captured_at: datetime | None = None
    metadata: dict = Field(default_factory=dict)


class VisualSearchResponse(BaseModel):
    request_id: str
    model_id: str
    results: list[VisualHit]
