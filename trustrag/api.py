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
_emb = Embedder(backend=os.getenv("TRUSTRAG_BACKEND", "sbert"))
_rag = RAG(Index.load(STORE, _emb), _emb, cache=SemanticCache(_emb, threshold=float(os.getenv("CACHE_THRESHOLD", "0.9"))))


class Ask(BaseModel):
    question: str
    namespace: str = "default"


@app.post("/ask")
def ask(body: Ask):
    return _rag.ask(body.question, namespace=body.namespace)


@app.get("/health")
def health():
    return {"status": "ok", "chunks": len(_rag.index.chunks)}
