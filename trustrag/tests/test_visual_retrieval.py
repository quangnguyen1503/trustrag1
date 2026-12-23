"""Kiểm thử Visual Retrieval không cần tải weights CLIP."""
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient, models
from PIL import Image
from io import BytesIO

from trustrag.visual.config import VisualSettings
from trustrag.visual_api import create_app


class FakeEncoder:
    """Vector giả cố định để test route, filter và data contract."""
    def encode_text(self, query):
        return [1.0] + [0.0] * 511

    def encode_image(self, path):
        return [1.0] + [0.0] * 511


def test_search_and_metadata_filter():
    client = QdrantClient(":memory:")
    client.create_collection("visual", vectors_config=models.VectorParams(size=512, distance=models.Distance.COSINE))
    points = [
        models.PointStruct(id="00000000-0000-0000-0000-000000000001", vector=[1.0] + [0.0] * 511,
                           payload={"asset_id":"red-1", "media_type":"image", "camera_id":"street-1", "tags":["red"]}),
        models.PointStruct(id="00000000-0000-0000-0000-000000000002", vector=[0.9, 0.1] + [0.0] * 510,
                           payload={"asset_id":"blue-1", "media_type":"image", "camera_id":"park-1", "tags":["blue"]}),
    ]
    client.upsert("visual", points)
    settings = VisualSettings(collection="visual", qdrant_path="unused")
    with TestClient(create_app(settings, FakeEncoder(), client)) as app:
        response = app.post("/visual/search", json={
            "query":"người mặc áo đỏ", "top_k":5,
            "filters":{"camera_ids":["street-1"], "tags":["red"]},
        })
    assert response.status_code == 200
    assert [row["asset_id"] for row in response.json()["results"]] == ["red-1"]
    client.close()


def test_score_threshold_can_return_no_matches():
    client = QdrantClient(":memory:")
    client.create_collection("visual", vectors_config=models.VectorParams(size=512, distance=models.Distance.COSINE))
    vector = [0.2, 0.979795897] + [0.0] * 510
    client.upsert("visual", [models.PointStruct(
        id="00000000-0000-0000-0000-000000000003", vector=vector,
        payload={"asset_id":"weak-match", "media_type":"image"})])
    settings = VisualSettings(collection="visual", qdrant_path="unused")
    with TestClient(create_app(settings, FakeEncoder(), client)) as app:
        response = app.post("/visual/search", json={"query":"ô tô", "score_threshold":0.24})
    assert response.status_code == 200 and response.json()["results"] == []
    client.close()


def test_search_rejects_blank_query():
    client = QdrantClient(":memory:")
    settings = VisualSettings(collection="visual", qdrant_path="unused")
    with TestClient(create_app(settings, FakeEncoder(), client)) as app:
        response = app.post("/visual/search", json={"query":"   "})
    assert response.status_code == 422
    client.close()


def test_upload_index_and_serve_image(tmp_path):
    client = QdrantClient(":memory:")
    settings = VisualSettings(collection="visual", qdrant_path="unused", media_path=str(tmp_path))
    image = Image.new("RGB", (16, 16), "red")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    with TestClient(create_app(settings, FakeEncoder(), client)) as app:
        uploaded = app.post("/visual/upload?camera_id=cam-1&tags=red%2Cstreet", content=buffer.getvalue(),
                            headers={"Content-Type":"image/png"})
        assert uploaded.status_code == 200
        asset_id = uploaded.json()["asset_id"]
        found = app.post("/visual/search", json={"query":"áo đỏ", "filters":{"tags":["red"]}})
        assert found.json()["results"][0]["asset_id"] == asset_id
        assert app.get(f"/visual/assets/{asset_id}").status_code == 200
        assert "Index ảnh" in app.get("/").text
        assert "/visual-ui/app.js" in app.get("/").text
        assert "visual/search" in app.get("/visual-ui/app.js").text
    client.close()
