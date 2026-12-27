"""Cấu hình Visual Retrieval. Model contract được khai báo từ môi trường."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class VisualSettings:
    """Thông tin cần khớp với pipeline đã lập chỉ mục ảnh."""

    collection: str
    qdrant_path: str
    person_collection: str = "visual_persons_v1"
    media_path: str = "store/visual-media"
    dimension: int = 512
    vector_name: str | None = None
    timeout_seconds: float = 5.0

    @classmethod
    def from_env(cls):
        """Tạo cấu hình từ biến môi trường.

        `TRUSTRAG_VISUAL_DIMENSION` phải trùng với hai CLIP encoder. Các biến
        còn lại chọn collection Qdrant, nơi lưu database và ảnh đã upload.
        Nếu không khai báo, dùng cấu hình demo local mặc định.
        """
        dimension = int(os.getenv("TRUSTRAG_VISUAL_DIMENSION", "512"))
        if dimension != 512:
            raise ValueError("Encoder demo hiện dùng vector 512 chiều. Đổi model cần thay cả hai encoder.")
        collection = os.getenv("TRUSTRAG_VISUAL_COLLECTION", "visual_images_v1")
        person_collection = os.getenv("TRUSTRAG_VISUAL_PERSON_COLLECTION", "visual_persons_v1")
        if collection == person_collection:
            raise ValueError("Image và person-crop cần collection riêng để không trộn vector.")
        return cls(
            dimension=dimension,
            collection=collection,
            person_collection=person_collection,
            qdrant_path=os.getenv("TRUSTRAG_QDRANT_PATH", "store/visual-qdrant"),
            media_path=os.getenv("TRUSTRAG_VISUAL_MEDIA_PATH", "store/visual-media"),
            vector_name=os.getenv("TRUSTRAG_VISUAL_VECTOR_NAME") or None,
            timeout_seconds=float(os.getenv("TRUSTRAG_VISUAL_TIMEOUT", "5")),
        )
