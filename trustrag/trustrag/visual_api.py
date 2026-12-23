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
    """Có thể tiêm fake encoder/client khi test, production lấy cấu hình từ env."""
    @asynccontextmanager
    async def lifespan(app):
        config = settings or VisualSettings.from_env()
        app.state.visual_media_path = Path(config.media_path)
        app.state.visual_media_path.mkdir(parents=True, exist_ok=True)
        client = qdrant_client or QdrantClient(path=config.qdrant_path, timeout=config.timeout_seconds)
        if not client.collection_exists(config.collection):
            client.create_collection(config.collection, vectors_config=models.VectorParams(
                size=config.dimension, distance=models.Distance.COSINE))
        query_encoder = encoder or ClipEncoder()
        repository = QdrantVisualRepository(client, config.collection, config.dimension, config.vector_name)
        repository.check_dimension()
        app.state.visual_service = VisualSearchService(
            query_encoder, repository,
            f"text={ClipEncoder.TEXT_MODEL};image={ClipEncoder.IMAGE_MODEL}",
        )
        try:
            yield
        finally:
            if qdrant_client is None:
                client.close()

    app = FastAPI(title="TrustRAG Visual Retrieval", version="0.1.0", lifespan=lifespan)
    app.include_router(router)
    ui_dir = Path(__file__).with_name("visual") / "ui"
    app.mount("/visual-ui", StaticFiles(directory=ui_dir), name="visual-ui")

    @app.get("/", include_in_schema=False)
    async def visual_home():
        return FileResponse(ui_dir / "index.html")

    @app.get("/health", tags=["Health"])
    async def health():
        service = getattr(app.state, "visual_service", None)
        return {"status": "ok" if service else "starting", "module": "visual-retrieval"}

    return app


app = create_app()
