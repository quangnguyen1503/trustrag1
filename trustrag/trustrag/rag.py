import time

from .llm import generate, llm_available
from .prompt import NO_INFO, build_prompt
from .purchase_rules import asks_about_purchase_advance, purchase_advance_sources
from .rerank import RERANK_CANDIDATES


class RAG:
    """Luồng: (cache) -> truy xuất top-k -> (từ chối nếu điểm quá thấp) -> sinh câu trả lời -> lưu cache."""

    def __init__(self, index, embedder, cache=None, k: int = 3, min_score: float = 0.0, use_llm: bool | None = None,
                 *, reranker=None):
        # Nối kho đoạn, bộ mã hóa và cache. k là số đoạn giữ lại, min_score là điểm tối thiểu để trả lời.
        self.index = index
        self.embedder = embedder
        self.cache = cache
        self.k = k
        self.min_score = min_score  # dưới ngưỡng này thì trả lời "không tìm thấy" mà không gọi LLM
        # None nghĩa là tự quyết định từ cấu hình môi trường. True hoặc False chọn chế độ rõ ràng.
        self.use_llm = llm_available() if use_llm is None else use_llm
        self.reranker = reranker

    def retrieve(self, question: str, *, limit: int | None = None):
        # encode() trả một hàng cho một câu hỏi. Lấy hàng đầu rồi đổi mỗi vị trí kết quả thành đoạn thật.
        q = self.embedder.encode(question)[0]
        k = self.k if limit is None else limit
        return [(self.index.chunks[i], s) for i, s in self.index.search(q, k)]

    def ask(self, question: str, namespace: str = "default", *, include_context: bool = False) -> dict:
        # Trả dict gồm câu trả lời, nguồn, trạng thái cache và độ trễ. include_context kèm nội dung đoạn để kiểm tra.
        t0 = time.perf_counter()

        needs_advance_evidence = asks_about_purchase_advance(question)
        # Câu hỏi tạm ứng phải qua bước kiểm tra bằng chứng, kể cả khi cache có câu gần giống.
        cache = None if needs_advance_evidence else self.cache
        if cache is not None:
            ans, score = cache.get(question, namespace)
            if ans is not None:
                # return kết thúc hàm ngay vì cache đã có đáp án, nên không truy xuất tài liệu lần nữa.
                result = {"answer": ans, "cached": True, "cache_score": round(score, 3), "sources": [],
                          "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
                if include_context:
                    result["context"] = []
                return result

        hits = self.retrieve(question) if self.reranker is None else self.retrieve(question, limit=RERANK_CANDIDATES)
        # Chặn câu thiếu bằng chứng bằng cosine cao nhất trước khi xếp lại. Điểm reranker là thang riêng.
        below_threshold = not hits or hits[0][1] < self.min_score
        if self.reranker is not None and not below_threshold:
            hits = self.reranker.rerank(question, hits)
        # Lọc trước khi cắt về k để vẫn dùng được điều khoản tạm ứng ở hạng thấp hơn.
        answer_hits = purchase_advance_sources(hits) if needs_advance_evidence else hits
        if self.reranker is not None:
            hits = hits[:self.k]
            answer_hits = answer_hits[:self.k]
        if below_threshold or not answer_hits:
            answer, sources = NO_INFO, []
        else:
            chunks = [c for c, _ in answer_hits]
            if self.use_llm:
                answer = generate(build_prompt(question, chunks))
            else:
                answer = f"{chunks[0]['text']} [1]"  # chế độ không LLM: trích đoạn khớp nhất
            sources = [{"id": c["id"], "score": round(s, 3)} for c, s in answer_hits]

        if cache is not None and answer != NO_INFO:
            cache.put(question, answer, namespace)

        result = {"answer": answer, "cached": False, "cache_score": None, "sources": sources,
                  "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
        if include_context:
            # Khi từ chối, giữ các đoạn đã tìm để xem lý do. Khi trả lời, giữ đúng thứ tự nguồn dùng cho [1], [2]...
            context_hits = answer_hits if sources else hits
            result["context"] = [{**chunk, "score": score} for chunk, score in context_hits]
        return result
