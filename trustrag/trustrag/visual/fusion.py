"""Xếp hạng dùng chung cho API và phép thử lại từ điểm đã lưu."""


def _normalize(values):
    """Đưa điểm trong cùng một truy vấn về [0, 1] để tránh lệch thang đo."""
    low, high = min(values), max(values)
    if high == low:
        # Nếu mọi ảnh đều bằng điểm, nguồn này không giúp phân biệt các ảnh.
        return [0.0] * len(values)
    return [(value - low) / (high - low) for value in values]


def rank_vlm(retrieval, vlm, weight, min_score):
    """Trả các cặp (vị trí gốc, điểm cuối) sau khi kết hợp và lọc.

    Cả hai danh sách phải cùng thứ tự lấy từ retrieval. Khi điểm bằng nhau,
    sort ổn định giữ nguyên thứ tự đó. Trọng số 0 và 1 giữ thang điểm gốc.
    """
    if len(retrieval) != len(vlm):
        raise ValueError("Thiếu điểm VLM cho ứng viên.")
    if not retrieval:
        return []
    if weight == 1:
        scores = vlm
    elif weight == 0:
        scores = retrieval
    else:
        scores = [
            (1 - weight) * first + weight * second
            for first, second in zip(_normalize(retrieval), _normalize(vlm), strict=True)
        ]
    # Áp ngưỡng lên điểm Qwen thô. Nếu dùng điểm đã chuẩn hóa, ảnh đầu
    # luôn có thể đạt 1 ngay cả khi toàn bộ ảnh đều rất ít liên quan.
    eligible = [(i, score) for i, score in enumerate(scores)
                if min_score is None or vlm[i] >= min_score]
    return sorted(eligible, key=lambda item: item[1], reverse=True)
