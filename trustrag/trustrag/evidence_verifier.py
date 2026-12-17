"""Buổi 3. Kiểm tra một kết luận dựa trên một đoạn nguồn bằng NLI."""

from dataclasses import dataclass
from pathlib import Path


MODEL = "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli"
# File này nằm sâu hơn buoi_2_nli.py một cấp nên đi lên hai thư mục.
FOLDER = Path(__file__).resolve().parent.parent / "store" / "nli-model"


def load_model():
    """Buổi 2 và 3 dùng chung trọng số. Chỉ tải khi máy chưa có model."""
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    if not (FOLDER / "model.safetensors").is_file():
        from huggingface_hub import snapshot_download

        snapshot_download(MODEL, local_dir=FOLDER,
                          allow_patterns=["*.json", "model.safetensors", "spm.model"])
    tokenizer = AutoTokenizer.from_pretrained(FOLDER, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(FOLDER, local_files_only=True)
    model.eval()  # Tắt dropout để chạy dự đoán.
    return tokenizer, model


@dataclass
class Verification:
    """Gom kết quả vào một đối tượng để bên gọi đọc được cả điểm và quyết định."""
    label: str                 # Nhãn có điểm cao nhất.
    scores: dict[str, float]    # Điểm của cả ba nhãn, tra theo tên.
    supported: bool            # True chỉ có nghĩa là kết luận vượt qua bước kiểm tra NLI.


def decide(scores: dict[str, float], threshold: float) -> Verification:
    """Tách quy tắc quyết định khỏi model để thử nhiều ngưỡng mà không cần chạy AI lại."""
    if not 0 <= threshold <= 1:
        raise ValueError("Ngưỡng phải nằm trong khoảng từ 0 đến 1.")
    # max duyệt các tên nhãn, key cho biết dùng điểm của nhãn để so sánh.
    label = max(scores, key=scores.get)
    # Ngưỡng áp dụng riêng cho entailment. Neutral 99% vẫn không đạt.
    supported = label == "entailment" and scores["entailment"] >= threshold
    return Verification(label, scores, supported)


class EvidenceVerifier:
    """Tạo một lần rồi dùng lại cho nhiều cặp bằng chứng và kết luận."""

    def __init__(self):
        # self giữ hai đối tượng này để verify() không phải nạp lại trọng số mỗi lượt.
        self.tokenizer, self.model = load_model()

    def verify(self, premise: str, hypothesis: str, threshold: float = 0.8) -> Verification:
        """Chấm quan hệ P và H. Câu hỏi gốc cần được kiểm tra riêng."""
        import torch

        if not premise.strip() or not hypothesis.strip():
            raise ValueError("Cần cả đoạn bằng chứng và kết luận.")
        inputs = self.tokenizer(premise, hypothesis, return_tensors="pt")
        # Tránh âm thầm cắt mất điều kiện quan trọng nằm ở cuối câu.
        if inputs["input_ids"].shape[1] > self.model.config.max_position_embeddings:
            raise ValueError("Cặp câu quá dài. Hãy chọn đoạn bằng chứng ngắn hơn.")

        with torch.inference_mode():
            # Như buổi 2, lấy hàng đầu tiên vì mỗi lượt chỉ có một cặp câu.
            logits = self.model(**inputs).logits[0]
            probs = torch.softmax(logits.float(), dim=-1)

        # Đọc thứ tự nhãn từ model, không dùng số phím 1/2/3 của bài tập.
        scores = {}
        for i, probability in enumerate(probs.tolist()):
            name = self.model.config.id2label[i]
            scores[name] = probability
        return decide(scores, threshold)
