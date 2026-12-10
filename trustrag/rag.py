import time

from .llm import generate, llm_available
from .prompt import NO_INFO, build_prompt


class RAG:
    """Luồng: (cache) -> truy xuất top-k -> (từ chối nếu điểm quá thấp) -> sinh câu trả lời -> lưu cache."""

    def __init__(self, index, embedder, cache=None, k: int = 3, min_score: float = 0.0, use_llm: bool | None = None):
        self.index = index
        self.embedder = embedder
        self.cache = cache
        self.k = k
        self.min_score = min_score  # dưới ngưỡng này thì trả lời "không tìm thấy" mà không gọi LLM
        self.use_llm = llm_available() if use_llm is None else use_llm

    def retrieve(self, question: str):
        q = self.embedder.encode(question)[0]
        return [(self.index.chunks[i], s) for i, s in self.index.search(q, self.k)]

    def ask(self, question: str, namespace: str = "default", *, include_context: bool = False) -> dict:
        t0 = time.perf_counter()

        if self.cache is not None:
            ans, score = self.cache.get(question, namespace)
            if ans is not None:
                result = {"answer": ans, "cached": True, "cache_score": round(score, 3), "sources": [],
                          "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
                if include_context:
                    result["context"] = []
                return result

        hits = self.retrieve(question)
        if not hits or hits[0][1] < self.min_score:
            answer, sources = NO_INFO, []
        else:
            chunks = [c for c, _ in hits]
            if self.use_llm:
                answer = generate(build_prompt(question, chunks))
            else:
                answer = f"{chunks[0]['text']} [1]"  # chế độ không LLM: trích đoạn khớp nhất
            sources = [{"id": c["id"], "score": round(s, 3)} for c, s in hits]

        if self.cache is not None and answer != NO_INFO:
            self.cache.put(question, answer, namespace)

        result = {"answer": answer, "cached": False, "cache_score": None, "sources": sources,
                  "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
        if include_context:
            result["context"] = [{**chunk, "score": score} for chunk, score in hits]
        return result
