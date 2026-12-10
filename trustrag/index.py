import json
import pickle
from pathlib import Path

import numpy as np

from .chunking import chunk_text, clean_markdown


class Index:
    """Kho vector đơn giản: danh sách chunk + ma trận vector (n, d). Đủ dùng cho vài nghìn chunk."""

    def __init__(self, chunks: list[dict], vectors: np.ndarray):
        self.chunks = chunks
        self.vectors = vectors

    @staticmethod
    def build(docs_dir, embedder, max_chars: int = 200, overlap_sents: int = 1) -> "Index":
        chunks = []
        for path in sorted(Path(docs_dir).glob("*.md")):
            text = clean_markdown(path.read_text(encoding="utf-8"))
            for i, c in enumerate(chunk_text(text, max_chars, overlap_sents)):
                chunks.append({"id": f"{path.stem}#{i}", "doc": path.stem, "text": c})
        # Thêm tên tài liệu vào văn bản được embed để chunk "biết" nó thuộc chủ đề nào
        texts = [f'{c["doc"].replace("_", " ")}: {c["text"]}' for c in chunks]
        embedder.fit(texts)
        return Index(chunks, embedder.encode(texts))

    def save(self, out_dir, embedder=None) -> None:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "chunks.json").write_text(json.dumps(self.chunks, ensure_ascii=False, indent=2), encoding="utf-8")
        np.save(out / "vectors.npy", self.vectors)
        if embedder is not None and embedder.backend == "tfidf":
            with open(out / "tfidf.pkl", "wb") as f:
                pickle.dump(embedder.vec, f)

    @staticmethod
    def load(in_dir, embedder) -> "Index":
        inp = Path(in_dir)
        chunks = json.loads((inp / "chunks.json").read_text(encoding="utf-8"))
        vectors = np.load(inp / "vectors.npy")
        pkl = inp / "tfidf.pkl"
        if embedder.backend == "tfidf" and pkl.exists():
            with open(pkl, "rb") as f:
                embedder.vec = pickle.load(f)
            embedder._fitted = True
        return Index(chunks, vectors)

    def search(self, qvec: np.ndarray, k: int = 3) -> list[tuple[int, float]]:
        scores = self.vectors @ qvec
        top = np.argsort(-scores)[:k]
        return [(int(i), float(scores[i])) for i in top]
