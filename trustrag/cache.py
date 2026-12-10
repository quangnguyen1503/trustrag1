import time


class SemanticCache:
    """Cache theo ngữ nghĩa: câu hỏi mới có cosine >= threshold với câu đã lưu thì trả lại đáp án cũ.

    - namespace: tách theo người dùng/tenant để không trả đáp án của người này cho người khác.
    - ttl_seconds: hết hạn để tránh trả đáp án cũ khi tài liệu đã đổi.
    Bản này lưu trong bộ nhớ; muốn bền vững hãy thay bằng Redis (xem README, giai đoạn mở rộng).
    """

    def __init__(self, embedder, threshold: float = 0.9, ttl_seconds: int = 3600):
        self.embedder = embedder
        self.threshold = threshold
        self.ttl = ttl_seconds
        self.items = []  # (namespace, vector, answer, timestamp)

    def get(self, question: str, namespace: str = "default"):
        q = self.embedder.encode(question)[0]
        now = time.time()
        best, best_s = None, -1.0
        for ns, vec, ans, ts in self.items:
            if ns != namespace or now - ts > self.ttl:
                continue
            s = float(q @ vec)
            if s > best_s:
                best, best_s = ans, s
        if best is not None and best_s >= self.threshold:
            return best, best_s
        return None, best_s

    def put(self, question: str, answer: str, namespace: str = "default") -> None:
        self.items.append((namespace, self.embedder.encode(question)[0], answer, time.time()))
