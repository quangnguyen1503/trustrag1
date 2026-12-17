import numpy as np


class Embedder:
    """Bọc hai cách tạo vector:

    - "sbert": mô hình embedding đa ngữ (dùng cho kết quả thật, hiểu nghĩa).
    - "tfidf": TF-IDF theo n-gram ký tự (chạy offline, chỉ khớp theo mặt chữ, dùng để thử nhanh/kiểm thử).
    Mọi vector trả về đều đã chuẩn hóa L2 nên tích vô hướng = cosine.
    """

    def __init__(self, backend: str = "sbert", model_name: str = "paraphrase-multilingual-MiniLM-L12-v2"):
        # self giữ cấu hình cho lần gọi fit() và encode() sau này. backend là cách đổi chữ thành vector.
        self.backend = backend
        if backend == "sbert":
            from sentence_transformers import SentenceTransformer

            self.model = SentenceTransformer(model_name)
        elif backend == "tfidf":
            from sklearn.feature_extraction.text import TfidfVectorizer

            # TF-IDF dùng cụm 2–4 ký tự trong từng từ làm đặc trưng để so độ giống nhau.
            self.vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
            self._fitted = False
        else:
            raise ValueError(f"backend không hợp lệ: {backend}")

    def fit(self, texts):
        # TF-IDF học bộ đặc trưng và trọng số từ tài liệu. SBERT đã được huấn luyện sẵn.
        if self.backend == "tfidf":
            self.vec.fit(texts)
            self._fitted = True
        return self  # Trả lại đối tượng để có thể viết Embedder(...).fit(...).

    def encode(self, texts) -> np.ndarray:
        # Nhận một chuỗi hoặc danh sách chuỗi. Kết quả luôn là ma trận NumPy, mỗi dòng là một vector.
        if isinstance(texts, str):
            texts = [texts]
        if self.backend == "sbert":
            return np.asarray(self.model.encode(texts, normalize_embeddings=True), dtype=np.float32)
        if not self._fitted:
            raise RuntimeError("Backend tfidf cần fit() hoặc tải chỉ mục trước khi encode")
        # transform() dùng bộ đặc trưng đã học để câu hỏi và tài liệu có cùng các cột.
        return self.vec.transform(texts).toarray().astype(np.float32)
