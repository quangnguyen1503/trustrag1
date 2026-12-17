"""Dịch vụ HTTP tùy chọn. Chạy: uvicorn trustrag.api:app --port 8000
Cần: pip install fastapi uvicorn. Biến môi trường TRUSTRAG_BACKEND=sbert|tfidf (mặc định sbert).
"""
import os

from fastapi import FastAPI
from pydantic import BaseModel

from .cache import SemanticCache
from .cli import STORE
from .embedding import Embedder
from .index import Index
from .rag import RAG

app = FastAPI(title="TrustRAG")
# Tạo một RAG khi nạp dịch vụ để các yêu cầu HTTP dùng chung chỉ mục và cache trong tiến trình.
_emb = Embedder(backend=os.getenv("TRUSTRAG_BACKEND", "sbert"))
_rag = RAG(Index.load(STORE, _emb), _emb, cache=SemanticCache(_emb, threshold=float(os.getenv("CACHE_THRESHOLD", "0.9"))))


class Ask(BaseModel):
    # Pydantic đọc JSON gửi lên theo các trường này và dùng "default" nếu thiếu namespace.
    question: str
    namespace: str = "default"


@app.post("/ask")
def ask(body: Ask):
    # @app.post gắn hàm với POST /ask. body chứa câu hỏi đã được kiểm tra kiểu và nhóm cache.
    return _rag.ask(body.question, namespace=body.namespace)


@app.get("/health")
def health():
    # GET /health trả trạng thái và số đoạn đã nạp để kiểm tra dịch vụ.
    return {"status": "ok", "chunks": len(_rag.index.chunks)}
