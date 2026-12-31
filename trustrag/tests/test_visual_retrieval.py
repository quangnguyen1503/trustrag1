"""Kiểm thử Visual Retrieval không cần tải weights CLIP."""
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient, models
from PIL import Image
from io import BytesIO
import pytest

from trustrag.visual.config import VisualSettings
from trustrag.visual_api import create_app
from trustrag.visual.shirt_color import shirt_color


class FakeEncoder:
    """Vector giả cố định để test route, filter và data contract."""
    def encode_text(self, query):
        return [1.0] + [0.0] * 511

    def encode_image(self, path):
        return [1.0] + [0.0] * 511


def test_weighted_rerank_and_shirt_filter(tmp_path):
    """Ảnh có quần đỏ không được hưởng điểm crop của người mặc áo xanh."""
    client = QdrantClient(":memory:")
    settings = VisualSettings(collection="visual", qdrant_path="unused", media_path=str(tmp_path))

    def point(index, name, score, **extra):
        # Vector đơn vị có cosine với FakeEncoder bằng đúng tọa độ đầu.
        return models.PointStruct(
            id=index, vector=[score, (1 - score**2)**0.5] + [0.0] * 510,
            payload={"asset_id": name, "media_uri": str(tmp_path / f"{name}.png"), **extra},
        )

    scene = Image.new("RGB", (100, 100), "blue")
    scene.paste("red", (0, 60, 100, 100))
    scene.save(tmp_path / "pants.png")
    scene.paste("red", (50, 0, 100, 60))
    scene.save(tmp_path / "shirt.png")
    Image.new("RGB", (100, 100), "red").save(tmp_path / "no-box.png")
    with TestClient(create_app(settings, FakeEncoder(), client)) as app:
        client.upsert("visual", [
            point(1, "pants", 0.8), point(2, "shirt", 0.6), point(3, "no-box", 0.5),
            point(4, "outside", 1.0), point(5, "too-low", 0.1),
        ])
        query = dict(query="Người mặc áo đỏ.", top_k=5, rerank=True,
                     filters={"asset_ids": ["pants", "shirt", "no-box", "too-low"]})
        assert app.post("/visual/search", json=query).status_code == 503
        client.upsert(settings.person_collection, [
            point(1, "pants", 0.7, bbox=[0, 0, 1, 1]),
            point(2, "shirt", 1.0, bbox=[0, 0, 0.5, 1]),
            point(3, "shirt", 0.9, bbox=[0.5, 0, 1, 1]),
            point(4, "too-low", 1.0, bbox=[0, 0, 1, 1]),
        ])
        raw = app.post("/visual/search", json={**query, "rerank_weight": 0}).json()
        assert [row["asset_id"] for row in raw["results"]] == ["pants", "shirt", "no-box"]
        weighted = app.post("/visual/search", json=query).json()
        assert weighted["results"][0]["score"] == pytest.approx(0.9)
        assert weighted["results"][1]["score"] == pytest.approx(0.8)
        filtered = app.post("/visual/search", json={**query, "verify_shirt_color": True}).json()
        assert filtered["shirt_color"] == "đỏ"
        assert [row["asset_id"] for row in filtered["results"]] == ["shirt", "no-box"]
        shirt, fallback = filtered["results"]
        assert shirt["color_source"] == "torso" and shirt["score"] == pytest.approx(0.825)
        assert fallback["color_source"] == "image" and fallback["crop_score"] is None
        assert app.post("/visual/search", json={**query, "rerank_weight": 1.1}).status_code == 422
        assert app.post("/visual/search", json={**query, "granularity": "person"}).status_code == 422
    client.close()


def test_shirt_color_is_explicit():
    assert shirt_color("Người mặc ÁO KHOÁC màu xanh neon.") == "xanh neon"
    assert shirt_color("Người mặc áo thể thao, có túi đỏ") is None
    assert shirt_color("Người không mặc áo đỏ") is None
    assert shirt_color("Áo tím hoặc áo vàng") is None


def test_vlm_rerank_contract(tmp_path):
    """Kiểm tra Top-N, Top-K, loại điểm thấp và lỗi model, không tải trọng số."""
    from unittest.mock import Mock

    client = QdrantClient(":memory:")
    settings = VisualSettings(collection="visual", qdrant_path="unused", media_path=str(tmp_path))
    with TestClient(create_app(settings, FakeEncoder(), client)) as http:
        points = [
            models.PointStruct(
                id=index, vector=[cosine, (1 - cosine**2)**0.5] + [0.0] * 510,
                payload={"asset_id": str(index), "media_uri": f"{index}.jpg"},
            )
            for index, cosine in enumerate((0.9, 0.8, 0.7, 0.6))
        ]
        client.upsert("visual", points)
        vlm = Mock()
        vlm.score_pairs.return_value = [0.1, 0.2, 0.95]
        http.app.state.visual_service.vlm = vlm
        query = dict(query="Người mặc áo đỏ.", top_k=2, vlm_candidates=3)
        before = http.post("/visual/search", json=query).json()
        assert [hit["asset_id"] for hit in before["results"]] == ["0", "1"]
        vlm.score_pairs.assert_not_called()
        query["vlm_rerank"] = True
        after = http.post("/visual/search", json=query).json()
        vlm.score_pairs.assert_called_once_with(query["query"], ["0.jpg", "1.jpg", "2.jpg"], max_pixels=65536)
        assert after["vlm_scored"] == 3 and after["ranking_method"] == "qwen3_vl"
        assert [hit["retrieval_rank"] for hit in after["results"]] == [3, 2]
        first = after["results"][0]
        assert first["vlm_score"] == first["score"] == 0.95
        assert first["retrieval_score"] == pytest.approx(0.7)
        filtered = http.post("/visual/search", json={**query, "vlm_min_score": 0.5}).json()
        assert [hit["asset_id"] for hit in filtered["results"]] == ["2"]
        mixed = http.post("/visual/search", json={
            **query, "vlm_max_pixels": 131072, "vlm_weight": 0.25, "vlm_min_score": 0.2,
        }).json()
        assert vlm.score_pairs.call_args.kwargs["max_pixels"] == mixed["vlm_max_pixels"] == 131072
        assert mixed["ranking_method"] == "vlm_fusion" and mixed["vlm_weight"] == 0.25
        assert [hit["asset_id"] for hit in mixed["results"]] == ["1", "2"]
        assert mixed["results"][0]["vlm_score"] == mixed["vlm_min_score"] == 0.2
        vlm.score_pairs.reset_mock()
        empty = http.post("/visual/search", json={**query, "score_threshold": 0.99}).json()
        assert empty["vlm_scored"] == 0 and not empty["results"]
        vlm.score_pairs.assert_not_called()
        for invalid in ({"vlm_candidates": 1}, {"granularity": "person"}, {"vlm_min_score": 1.1},
                        {"vlm_weight": -0.1}, {"vlm_weight": 1.1}, {"vlm_max_pixels": 999999}):
            assert http.post("/visual/search", json={**query, **invalid}).status_code == 422
        vlm.score_pairs.side_effect = FileNotFoundError("model")
        assert http.post("/visual/search", json=query).status_code == 503
    client.close()


@pytest.mark.parametrize("scores,k,weight,threshold,reason,budget", [
    ([], 2, 1, None, "empty", 0),
    ([0.5], 2, 1, None, "single", 0),
    ([0.5], 2, 0, 0.3, "required_filter", 1),
    ([0.5, 0.5], 2, 0, None, "zero_weight", 0),
    ([0.5, 0.497, 0.4], 2, 1, None, "close_lead", 2),
    ([0.5, 0.497, 0.4], 1, 1, None, "close_lead", 2),
    ([0.5, 0.5, 0.498, 0.4], 2, 1, None, "close_cutoff", 4),
    ([0.5, 0.45, 0.4], 2, 1, None, "separated", 0),
])
def test_adaptive_decision(scores, k, weight, threshold, reason, budget):
    """Bao gồm điểm đúng tại ngưỡng và trường hợp hai điều kiện cùng đúng."""
    from trustrag.visual.adaptive import route

    result = route(scores, k, weight, threshold)
    assert (result.reason, result.budget) == (reason, budget)
    assert result.available == len(scores)


def test_adaptive_api(tmp_path):
    """Kiểm chứng số ảnh thực sự chuyển cho Qwen và hạng trả về ở mỗi nhánh."""
    from unittest.mock import Mock

    settings = VisualSettings(collection="visual", qdrant_path="unused", media_path=str(tmp_path))
    client = QdrantClient(":memory:")
    with TestClient(create_app(settings, FakeEncoder(), client)) as http:
        vlm = Mock()
        http.app.state.visual_service.vlm = vlm
        client.upsert("visual", [
            models.PointStruct(id=i, vector=[s, (1 - s**2)**0.5] + [0.0] * 510,
                               payload={"asset_id": str(i), "media_uri": f"{i}.jpg"})
            for i, s in enumerate((0.9, 0.899, 0.7, 0.699, 0.6))
        ])
        params = dict(query="Tìm ảnh", adaptive=True, vlm_rerank=True, top_k=2, vlm_candidates=5)

        def search(**options):
            response = http.post("/visual/search", json={**params, **options})
            assert response.status_code == 200
            data = response.json()
            assert data["vlm_scored"] == data["routing"]["budget"]
            return data

        assert http.post("/visual/search", json={**params, "vlm_rerank": False}).status_code == 422
        assert search(score_threshold=0.99)["routing"]["reason"] == "empty"
        separated = search(filters={"asset_ids": ["0", "2", "4"]})
        assert separated["ranking_method"] == "cosine"
        assert [h["asset_id"] for h in separated["results"]] == ["0", "2"]
        vlm.score_pairs.assert_not_called()

        vlm.score_pairs.return_value = [0.1, 0.9]
        head = search()
        assert head["routing"]["reason"] == "close_lead"
        assert vlm.score_pairs.call_args.args[1] == ["0.jpg", "1.jpg"]
        assert [h["asset_id"] for h in head["results"]] == ["1", "0"]

        vlm.score_pairs.return_value = [0.1, 0.4, 0.3, 0.2, 0.9]
        expanded = search(top_k=3)
        assert expanded["routing"]["reason"] == "close_cutoff"
        assert len(vlm.score_pairs.call_args.args[1]) == expanded["vlm_scored"] == 5
        assert expanded["results"][0]["retrieval_rank"] == 5
        filtered = search(vlm_min_score=0.95)
        assert filtered["routing"]["reason"] == "required_filter"
        assert filtered["vlm_scored"] == 5 and not filtered["results"]
    client.close()


def test_vlm_fusion():
    """Kiểm tra điểm bằng nhau và ngưỡng áp lên điểm Qwen gốc trước khi lấy Top-K."""
    from trustrag.visual.fusion import rank_vlm

    assert rank_vlm([], [], 0.5, None) == []
    assert rank_vlm([0.3, 0.2], [0.2, 0.4], 0.5, None) == [(0, 0.5), (1, 0.5)]
    assert rank_vlm([0.3, 0.3], [0.2, 0.4], 0.5, 0.4) == [(1, 0.5)]
    assert rank_vlm([0.3], [0.2], 0.5, 0.3) == []
    assert rank_vlm([0.3], [0.4], 0, 0.4) == [(0, 0.3)]
    with pytest.raises(ValueError):
        rank_vlm([0.3], [], 0.5, None)


def test_vlm_experiment_replay():
    """Tách câu không có đáp án và chỉ chọn ngưỡng không làm rỗng câu có đáp án."""
    from trustrag.visual_vlm_experiment import replay, select_run

    queries = [
        dict(query_id="a", split="dev", relevant_asset_ids=["a1", "a2"], unknown_asset_ids=["a3"]),
        dict(query_id="b", split="dev_no_relevant", relevant_asset_ids=[]),
    ]
    pools = {
        "a": [dict(asset_id="a3", retrieval_score=0.4, vlm_score=0.4),
              dict(asset_id="a2", retrieval_score=0.3, vlm_score=0.5)],
        "b": [dict(asset_id="b1", retrieval_score=0.4, vlm_score=0.2)],
    }
    before, after, strict = [replay(queries, pools, 65536, 1, t) for t in (None, 0.3, 0.6)]
    assert before["no_relevant_correct_rate"] == 0
    assert after["mean_recall_at_k"] == 0.5 and after["mean_precision_at_k"] == 0.2
    assert after["mrr"] == 1 and after["no_relevant_correct_rate"] == 1
    assert select_run([before, strict]) is None
    assert select_run([before, after, strict]) is after


def test_vlm_pool_requires_unfiltered_scores():
    """Không suy ra hiệu quả trộn điểm từ Top-5 đã mất ứng viên hạng 6–10."""
    from trustrag.visual_vlm_experiment import candidates

    q = dict(query_id="a", split="dev", query="Áo đỏ", judged_asset_ids=["x", "y"])
    row = dict(**q, vlm_scored=2, top_results=[
        dict(asset_id="y", retrieval_rank=2), dict(asset_id="x", retrieval_rank=1)])
    report = dict(split="dev", dataset_sha256="test", k=10, vlm_candidates=10,
                  granularity="image", rerank=False, verify_shirt_color=False, vlm_scored=2,
                  ranking_method="qwen3_vl", score_threshold=0.22, vlm_min_score=None, per_query=[row])
    pool = candidates(report, [q], "test", 65536)
    assert [hit["asset_id"] for hit in pool["a"]] == ["x", "y"]
    with pytest.raises(ValueError):
        candidates(report, [q], "test", 131072)
    with pytest.raises(ValueError):
        candidates({**report, "vlm_min_score": 0.3}, [q], "test", 65536)
    row["top_results"].pop()
    with pytest.raises(ValueError):
        candidates(report, [q], "test", 65536)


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
