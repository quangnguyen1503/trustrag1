"""Chọn số ảnh gửi sang Qwen từ điểm CLIP sau bước crop và lọc tùy chọn."""
from .schemas import RoutingDecision

# Hai ngưỡng thực nghiệm trên Dev, theo đơn vị điểm retrieval, không phải xác suất.
# Đổi model hoặc chính sách thì nên đo lại và tăng phiên bản policy trong schema.
LEAD_MARGIN = 0.003
CUTOFF_MARGIN = 0.002


def route(scores: list[float], k: int, weight: float, min_score: float | None) -> RoutingDecision:
    """Nhận điểm đã xếp giảm dần của các ảnh duy nhất trong giới hạn vlm_candidates."""
    n = len(scores)
    # K là thứ hạng bắt đầu từ 1. Trong list Python, ảnh hạng K có chỉ số K-1.
    lead = scores[0] - scores[1] if n >= 2 else None
    cutoff = scores[k - 1] - scores[k] if n > k else None

    if not n:
        reason, budget = "empty", 0
    elif min_score is not None:
        # Bỏ qua VLM ở đây sẽ làm lọt ảnh chưa được kiểm tra bằng ngưỡng người dùng đặt.
        reason, budget = "required_filter", n
    elif weight == 0:
        reason, budget = "zero_weight", 0
    elif n == 1:
        reason, budget = "single", 0
    elif cutoff is not None and cutoff <= CUTOFF_MARGIN + 1e-12:
        # Có ảnh ngoài Top-K cạnh tranh sát điểm. Mở rộng đến toàn bộ ngân sách.
        reason, budget = "close_cutoff", n
    elif lead is not None and lead <= LEAD_MARGIN + 1e-12:
        # Chỉ cần đổi thứ tự trong nhóm đầu. Với K=1 cần ít nhất hai ảnh để so.
        reason, budget = "close_lead", min(n, max(k, 2))
    else:
        reason, budget = "separated", 0
    return RoutingDecision(reason=reason, budget=budget, available=n, lead_gap=lead, cutoff_gap=cutoff)
