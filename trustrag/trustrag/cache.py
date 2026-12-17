import time


class SemanticCache:
    """Cache theo ngữ nghĩa: câu hỏi mới có cosine >= threshold với câu đã lưu thì trả lại đáp án cũ.

    - namespace: tách theo người dùng/tenant để không trả đáp án của người này cho người khác.
    - ttl_seconds: hết hạn để tránh trả đáp án cũ khi tài liệu đã đổi.
    Bản này lưu trong bộ nhớ; muốn bền vững hãy thay bằng Redis (xem README, giai đoạn mở rộng).
    """

    def __init__(self, embedder, threshold: float = 0.9, ttl_seconds: int = 3600):
        # threshold là độ giống tối thiểu. ttl_seconds là số giây giữ hiệu lực của một mục cache.
        self.embedder = embedder
        self.threshold = threshold
        self.ttl = ttl_seconds
        self.items = []  # (namespace, vector, answer, timestamp)

    def get(self, question: str, namespace: str = "default"):
        # Tìm câu đã lưu giống nhất trong cùng namespace. Trả cặp (câu trả lời hoặc None, điểm).
        q = self.embedder.encode(question)[0]
        now = time.time()
        best, best_s = None, -1.0
        for ns, vec, ans, ts in self.items:
            # continue bỏ qua mục khác nhóm hoặc đã quá hạn và chuyển sang mục kế tiếp.
            if ns != namespace or now - ts > self.ttl:
                continue
            s = float(q @ vec)
            if s > best_s:
                best, best_s = ans, s
        if best is not None and best_s >= self.threshold:
            return best, best_s
        return None, best_s

    def put(self, question: str, answer: str, namespace: str = "default") -> None:
        # Ghi vector câu hỏi cùng câu trả lời, nhóm và thời điểm lưu để get() kiểm tra hạn.
        self.items.append((namespace, self.embedder.encode(question)[0], answer, time.time()))
