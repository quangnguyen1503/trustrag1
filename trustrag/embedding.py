import numpy as np


class Embedder:
    """Bọc hai cách tạo vector:

    - "sbert": mô hình embedding đa ngữ (dùng cho kết quả thật, hiểu nghĩa).
    - "tfidf": TF-IDF theo n-gram ký tự (chạy offline, chỉ khớp theo mặt chữ, dùng để thử nhanh/kiểm thử).
    Mọi vector trả về đều đã chuẩn hóa L2 nên tích vô hướng = cosine.
    """

    def __init__(self, backend: str = "sbert", model_name: str = "paraphrase-multilingual-MiniLM-L12-v2"):
        self.backend = backend
        if backend == "sbert":
            from sentence_transformers import SentenceTransformer

            self.model = SentenceTransformer(model_name)
        elif backend == "tfidf":
            from sklearn.feature_extraction.text import TfidfVectorizer

            self.vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
            self._fitted = False
        else:
            raise ValueError(f"backend không hợp lệ: {backend}")

    def fit(self, texts):
        if self.backend == "tfidf":
            self.vec.fit(texts)
            self._fitted = True
        return self

    def encode(self, texts) -> np.ndarray:
        if isinstance(texts, str):
            texts = [texts]
        if self.backend == "sbert":
            return np.asarray(self.model.encode(texts, normalize_embeddings=True), dtype=np.float32)
        if not self._fitted:
            raise RuntimeError("Backend tfidf cần fit() hoặc tải chỉ mục trước khi encode")
        return self.vec.transform(texts).toarray().astype(np.float32)
