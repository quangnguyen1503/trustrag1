"""Router nhẹ dùng hệ số logistic đã học. Không cần đọc nhãn lúc tìm ảnh."""
import hashlib
import json
from pathlib import Path
from statistics import pstdev

from .adaptive import route

MODEL = Path(__file__).with_name("router_weights.json")
FEATURES = ["top_score", "lead_gap", "cutoff_gap", "spread", "count", "words"]


def features(scores, query):
    """Chỉ lấy tín hiệu sẵn có trước Qwen. Hàm được dùng chung khi học và dự đoán."""
    return [scores[0], scores[0] - scores[1], scores[4] - scores[5] if len(scores) > 5 else 0,
            pstdev(scores), len(scores), len(query.split())]


def predict(model, vector):
    """Áp dụng StandardScaler rồi chọn lớp có logit lớn nhất. Không cần chạy softmax."""
    if model["features"] != FEATURES:
        raise ValueError("Phiên bản đặc trưng không khớp.")
    z = [(v - m) / s for v, m, s in zip(vector, model["mean"], model["scale"], strict=True)]
    logits = [b + sum(x * w for x, w in zip(z, weights, strict=True))
              for b, weights in zip(model["intercept"], model["coef"], strict=True)]
    # scikit-learn chỉ lưu một logit cho phân loại nhị phân.
    if len(logits) == 1:
        logits.insert(0, 0.0)
    return model["classes"][max(range(len(logits)), key=logits.__getitem__)]


def learned_route(scores, query, min_score):
    """Giữ ràng buộc lọc bắt buộc, chỉ học quyết định khi có ít nhất hai ảnh."""
    raw = MODEL.read_bytes()
    decision = route(scores, 5, 1, min_score)
    decision.policy = "logistic_v1"
    decision.model_hash = hashlib.sha256(raw).hexdigest()
    if len(scores) < 2 or min_score is not None:
        return decision
    action = predict(json.loads(raw), features(scores, query))
    decision.reason = "learned_" + action
    decision.budget = {"skip": 0, "head": min(5, len(scores)), "all": len(scores)}[action]
    return decision
