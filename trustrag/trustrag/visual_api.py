"""Ứng dụng Visual Retrieval độc lập để chạy cạnh TrustRAG hiện tại."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from qdrant_client import QdrantClient, models

from .visual.api import router
from .visual.config import VisualSettings
from .visual.encoder import ClipEncoder
from .visual.repository import QdrantVisualRepository
from .visual.service import VisualSearchService


def create_app(settings=None, encoder=None, qdrant_client=None):
    """Dựng FastAPI app độc lập cho module Visual Retrieval.

    Dependency injection cho settings, encoder và Qdrant client giúp tạo app
    với thành phần giả khi kiểm thử; lúc chạy thật, lifespan tự đọc env và tạo
    các dependency. Không khởi tạo Order Agent, MCP hoặc Retail database.
    """
    @asynccontextmanager
    async def lifespan(app):
        """Tạo tài nguyên lúc startup và đóng Qdrant lúc shutdown."""
        config = settings or VisualSettings.from_env()
        # Thư mục chứa file ảnh upload cần tồn tại trước khi endpoint nhận ảnh.
        app.state.visual_media_path = Path(config.media_path)
        app.state.visual_media_path.mkdir(parents=True, exist_ok=True)
        # Dùng client do caller truyền vào trong test; nếu không thì tạo local Qdrant.
        client = qdrant_client or QdrantClient(path=config.qdrant_path, timeout=config.timeout_seconds)
        # Collection rỗng vẫn được tạo để người dùng có thể bắt đầu index ảnh.
        if not client.collection_exists(config.collection):
            client.create_collection(config.collection, vectors_config=models.VectorParams(
                size=config.dimension, distance=models.Distance.COSINE))
        # Collection person-crop riêng giúp thử object-level mà không trộn vector
        # crop với embedding toàn ảnh trong baseline.
        if not client.collection_exists(config.person_collection):
            client.create_collection(config.person_collection, vectors_config=models.VectorParams(
                size=config.dimension, distance=models.Distance.COSINE))
        query_encoder = encoder or ClipEncoder()
        repository = QdrantVisualRepository(client, config.collection, config.dimension, config.vector_name)
        person_repository = QdrantVisualRepository(
            client, config.person_collection, config.dimension, config.vector_name
        )
        # Kiểm tra model/collection tương thích trước khi server báo ready.
        repository.check_dimension()
        person_repository.check_dimension()
        app.state.visual_service = VisualSearchService(
            query_encoder, repository,
            f"text={ClipEncoder.TEXT_MODEL};image={ClipEncoder.IMAGE_MODEL}",
            person_repository=person_repository,
        )
        try:
            yield
        finally:
            # Test sở hữu client truyền vào; app chỉ đóng client tự tạo.
            if qdrant_client is None:
                client.close()

    app = FastAPI(title="TrustRAG Visual Retrieval", version="0.1.0", lifespan=lifespan)
    app.include_router(router)
    ui_dir = Path(__file__).with_name("visual") / "ui"
    app.mount("/visual-ui", StaticFiles(directory=ui_dir), name="visual-ui")

    @app.get("/", include_in_schema=False)
    async def visual_home():
        """Trả trang UI tĩnh của Visual Retrieval."""
        return FileResponse(ui_dir / "index.html")

    @app.get("/health", tags=["Health"])
    async def health():
        """Báo trạng thái startup đơn giản cho health check."""
        service = getattr(app.state, "visual_service", None)
        return {"status": "ok" if service else "starting", "module": "visual-retrieval"}

    return app


app = create_app()
