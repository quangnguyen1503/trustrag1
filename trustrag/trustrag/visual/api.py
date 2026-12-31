"""Router độc lập cho tìm ảnh bằng query văn bản."""
from typing import Annotated
from io import BytesIO
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError

from .schemas import VisualSearchRequest, VisualSearchResponse
from .service import RerankUnavailable, VisualSearchService

router = APIRouter(prefix="/visual", tags=["Visual Retrieval"])


def get_service(request: Request) -> VisualSearchService:
    """Lấy service đã được tạo trong FastAPI lifespan.

    Nếu app chưa startup hoặc initialization lỗi, trả 503 thay vì lỗi thuộc tính
    khó hiểu. Dependency này được endpoint inject vào tham số `service`.
    """
    service = getattr(request.app.state, "visual_service", None)
    if service is None:
        raise HTTPException(503, "Visual Retrieval chưa sẵn sàng.")
    return service


VisualService = Annotated[VisualSearchService, Depends(get_service)]


@router.post("/search", response_model=VisualSearchResponse)
async def search(body: VisualSearchRequest, service: VisualService):
    """Nhận query đã validate và gọi service tìm kiếm.

    Pydantic parse request trước khi hàm chạy; service làm embedding và Qdrant
    search. Lỗi kết nối tạm thời được đổi thành HTTP 503 có thông báo rõ.
    """
    try:
        return await service.search(body)
    except RerankUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except (ConnectionError, TimeoutError) as exc:
        raise HTTPException(503, "Không kết nối được vector database.") from exc


@router.post("/upload")
async def upload_image(
    request: Request,
    service: VisualService,
    camera_id: str = Query(default="", max_length=100),
    tags: str = Query(default="", max_length=500),
    captured_at: str | None = Query(default=None, max_length=40),
):
    """Upload một ảnh, chuẩn hóa thành JPEG rồi index ngay vào Qdrant.

    Trình tự: đọc bytes -> giới hạn kích thước -> decode ảnh -> chuyển RGB và
    lưu file -> chuẩn hóa metadata -> encode/upsert. Nếu index lỗi thì xóa file
    vừa tạo để không để lại ảnh không có vector.
    """
    # Không tin Content-Type do client gửi; Pillow sẽ thật sự thử decode bytes.
    raw = await request.body()
    if not raw or len(raw) > 12 * 1024 * 1024:
        raise HTTPException(413, "Ảnh phải có dữ liệu và nhỏ hơn 12 MB.")
    asset_id = uuid4().hex
    media_root = request.app.state.visual_media_path
    image_path = media_root / f"{asset_id}.jpg"
    try:
        # `load()` đọc hết dữ liệu để phát hiện ảnh hỏng trước khi lưu.
        with Image.open(BytesIO(raw)) as image:
            image.load()
            image.convert("RGB").save(image_path, format="JPEG", quality=92, optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(415, "File tải lên không phải ảnh hợp lệ hoặc ảnh quá lớn.") from exc
    metadata = {"tags": [tag.strip() for tag in tags.split(",") if tag.strip()]}
    if camera_id.strip():
        metadata["camera_id"] = camera_id.strip()
    if captured_at:
        metadata["captured_at"] = captured_at
    try:
        # Inference là blocking; chuyển sang thread để không khóa event loop.
        point_id = await __import__("asyncio").to_thread(service.upload_image, asset_id, image_path, metadata)
    except Exception as exc:
        image_path.unlink(missing_ok=True)
        raise HTTPException(503, "Không encode hoặc index được ảnh.") from exc
    return {"asset_id": asset_id, "point_id": point_id, "media_uri": f"/visual/assets/{asset_id}", "metadata": metadata}


@router.get("/assets/{asset_id}", include_in_schema=False)
def get_asset(asset_id: str, service: VisualService):
    """Phục vụ ảnh theo ID đã index để UI hiển thị thumbnail.

    Repository tra path trong payload của Qdrant. API không nhận đường dẫn file
    do client gửi lên; ID không tồn tại thì trả 404.
    """
    path = service.asset_path(asset_id)
    if not path:
        raise HTTPException(404, "Không tìm thấy ảnh.")
    return FileResponse(path, media_type="image/jpeg")
