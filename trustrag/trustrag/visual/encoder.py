"""CLIP encoders cho ảnh và query tiếng Việt trong không gian chung 512 chiều."""
import numpy as np
from PIL import Image
from sentence_transformers import SentenceTransformer


class ClipEncoder:
    """Text dùng multilingual student; ảnh dùng image tower CLIP ViT-B/32 gốc."""

    TEXT_MODEL = "sentence-transformers/clip-ViT-B-32-multilingual-v1"
    IMAGE_MODEL = "clip-ViT-B-32"
    DIMENSION = 512

    def __init__(self):
        self.text_model = SentenceTransformer(self.TEXT_MODEL)
        self.image_model = SentenceTransformer(self.IMAGE_MODEL)

    def encode_text(self, query):
        """Encode câu tiếng Việt bằng multilingual text tower đã distill vào CLIP space."""
        vector = self.text_model.encode(query, normalize_embeddings=True, convert_to_numpy=True)
        return self._check(vector)

    def encode_image(self, path):
        """Encode ảnh bằng image tower tương thích, chuyển ảnh sang RGB."""
        with Image.open(path) as image:
            vector = self.image_model.encode(image.convert("RGB"), normalize_embeddings=True,
                                             convert_to_numpy=True)
        return self._check(vector)

    @classmethod
    def _check(cls, vector):
        vector = np.asarray(vector, dtype=np.float32).reshape(-1)
        if vector.shape != (cls.DIMENSION,) or not np.isfinite(vector).all():
            raise ValueError(f"CLIP vector cần dimension {cls.DIMENSION} và giá trị hữu hạn.")
        return vector.tolist()
