"""Kiểm tra router học mà không chạy CLIP hay Qwen."""
import json

import pytest
from pydantic import ValidationError

from trustrag.visual import learned
from trustrag.visual.schemas import VisualSearchRequest
from trustrag.visual_train_router import fit, label


def test_training_labels():
    """Ảnh hạng 6 phải được mở rộng mới lọt Top-5. Nếu hòa thì bỏ qua Qwen."""
    hits = [dict(asset_id=i, vlm_score=s) for i, s in enumerate([0.5, 0.8, 0.2, 0.3, 0.4, 0.9])]
    assert label(hits, {5})[0] == "all"
    assert label(hits, {1})[0] == "head"
    assert label(hits, {0})[0] == "skip"
    assert label(hits, {9})[0] == "skip"


def test_train_and_apply(tmp_path, monkeypatch):
    """Huấn luyện thử, nạp hệ số JSON và giữ nguyên các điều kiện bắt buộc."""
    scores = [0.5, 0.4, 0.3, 0.25, 0.24, 0.23]
    query = "Người đang chạy"
    rows = [dict(x=learned.features([s * scale for s in scores], query), action=action)
            for scale, action in [(0.1, "skip"), (1, "all")]]
    model = fit(rows)
    path = tmp_path / "weights.json"
    path.write_text(json.dumps(model), encoding="utf8")
    monkeypatch.setattr(learned, "MODEL", path)
    assert learned.learned_route(scores, query, None).budget == 6
    assert learned.learned_route([0.1 * s for s in scores], query, None).budget == 0
    assert learned.learned_route([], query, None).reason == "empty"
    assert learned.learned_route([0.3], query, None).budget == 0
    assert learned.learned_route([0.3], query, 0.2).budget == 1
    with pytest.raises(ValueError):
        fit(rows[:1])


def test_router_config():
    valid = dict(query="Áo đỏ", top_k=5, adaptive=True, learned_router=True,
                 vlm_rerank=True, rerank=True, verify_shirt_color=True, vlm_max_pixels=131072,
                 score_threshold=0.22)
    assert VisualSearchRequest(**valid).learned_router
    for change in (dict(top_k=10), dict(adaptive=False), dict(verify_shirt_color=False),
                   dict(vlm_weight=0.5), dict(vlm_candidates=20)):
        with pytest.raises(ValidationError):
            VisualSearchRequest(**{**valid, **change})
