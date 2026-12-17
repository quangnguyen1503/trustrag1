from .purchase_rules import prioritize_purchase_rules

RERANK_CANDIDATES = 5
RERANK_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"


class Reranker:
    """Xếp lại các đoạn ứng viên bằng cách đọc câu hỏi cùng từng đoạn."""

    def __init__(self, *, match_amount: bool = False):
        # Chỉ nạp mô hình khi bật reranker. Chạy trên CPU để dùng được cả trên máy không có GPU.
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(RERANK_MODEL, device="cpu")
        self.match_amount = match_amount

    def rerank(self, question: str, hits: list[tuple[dict, float]]) -> list[tuple[dict, float]]:
        # hits là danh sách (chunk, điểm cosine). Nếu kho trống thì không có cặp nào để chấm.
        if not hits:
            return []
        pairs = [(question, chunk["text"]) for chunk, _ in hits]
        scores = self.model.predict(pairs, show_progress_bar=False)
        # zip ghép mỗi điểm mới với đúng ứng viên. Khi bằng điểm, sorted giữ thứ tự tìm kiếm ban đầu.
        ranked = sorted(zip(hits, scores, strict=True), key=lambda item: item[1], reverse=True)
        # Điểm mới chỉ đổi thứ tự. Mỗi cặp trả về vẫn giữ cosine gốc để báo cáo dùng chung định dạng.
        ordered_hits = [hit for hit, _ in ranked]
        # Nếu bật tính năng, đưa quy định chứa đúng khoảng tiền lên trước các đoạn chỉ gần về nghĩa.
        if self.match_amount:
            return prioritize_purchase_rules(question, ordered_hits)
        return ordered_hits
