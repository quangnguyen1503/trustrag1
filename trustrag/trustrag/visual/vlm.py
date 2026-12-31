"""Chấm trực tiếp cặp (query tiếng Việt, ảnh gốc) bằng Qwen3-VL trên CPU."""
import json
import math
from pathlib import Path
from threading import Lock

from PIL import Image

MODEL_ID = "Qwen/Qwen3-VL-Reranker-2B"
REVISION = "4bd860ac4f15ad1897a214615cccc700f8f71818"
MODEL_DIR = Path("store/visual-vlm/qwen3-vl-reranker-2b")
INSTRUCTION = (
    "Retrieve images that match the search description. All requested clothing, "
    "accessories and actions must be visible on the same person."
)


def download():
    """Tải một lần bằng CLI. API chỉ mở model từ ổ đĩa, không tải lúc tìm kiếm."""
    from huggingface_hub import snapshot_download
    return snapshot_download(
        MODEL_ID, revision=REVISION, local_dir=MODEL_DIR,
        allow_patterns=["*.json", "*.jinja", "*.txt", "model.safetensors"],
    )


class LocalVLM:
    """Dùng chung một model cho các yêu cầu, không chiếm RAM khi chỉ chạy CLIP."""

    def __init__(self, directory=MODEL_DIR):
        self.directory = Path(directory)
        self.model = None
        self.lock = Lock()

    def _load(self):
        """Đọc cấu hình ảnh và tokenizer riêng vì module chỉ xử lý ảnh tĩnh."""
        if not (self.directory / "model.safetensors").is_file():
            raise FileNotFoundError("Thiếu trọng số Qwen3-VL")
        import torch
        from transformers import AutoImageProcessor, AutoTokenizer, Qwen3VLForConditionalGeneration

        self.processor = AutoImageProcessor.from_pretrained(
            self.directory, backend="pil", local_files_only=True,
        )
        self.tokenizer = AutoTokenizer.from_pretrained(self.directory, local_files_only=True)
        self.template = (self.directory / "additional_chat_templates/reranker.jinja").read_text("utf-8")
        labels = json.loads((self.directory / "1_LogitScore/config.json").read_text("utf-8"))
        self.labels = [labels["true_token_id"], labels["false_token_id"]]
        if self.tokenizer.convert_ids_to_tokens(self.labels) != ["yes", "no"]:
            raise ValueError("Cấu hình yes/no không khớp tokenizer.")
        self.model = Qwen3VLForConditionalGeneration.from_pretrained(
            self.directory, local_files_only=True, use_safetensors=True, dtype=torch.float32,
        ).eval()

    def _score(self, prompt, path, max_pixels):
        """Một lần forward cho mỗi ảnh. Lấy đúng hai logit ở vị trí trả lời."""
        import torch
        with Image.open(path) as image:
            # Giới hạn số điểm ảnh để thời gian chấm trên CPU không tăng theo ảnh gốc.
            vision = self.processor(
                images=image.convert("RGB"), return_tensors="pt",
                size={"shortest_edge": 32768, "longest_edge": max_pixels},
            )
        # Qwen ghép mỗi nhóm patch thành một token ảnh. Số chỗ trong prompt
        # phải khớp đúng số token sau ghép để vị trí không gian được tính đúng.
        count = int(vision.image_grid_thw.prod()) // self.processor.merge_size**2
        text = prompt.replace("<|image_pad|>", "<|image_pad|>" * count)
        tokens = self.tokenizer(text, return_tensors="pt", add_special_tokens=False,
                                return_token_type_ids=False)
        image_mask = (tokens.input_ids == self.model.config.image_token_id).long()
        logits = self.model(**tokens, **vision, mm_token_type_ids=image_mask,
                            logits_to_keep=1, use_cache=False).logits
        # Softmax giới hạn giữa yes và no. Đây là điểm xếp hạng, chưa hiệu chuẩn.
        score = torch.softmax(logits[0, -1, self.labels].float(), dim=0)[0].item()
        if not math.isfinite(score):
            raise ValueError("Điểm VLM không hữu hạn.")
        return score

    def score_pairs(self, query, paths, max_pixels=65536):
        """Dùng mẫu reranker của model, giữ nguyên nội dung truy vấn tiếng Việt."""
        import torch
        with self.lock, torch.inference_mode():
            if self.model is None:
                self._load()
            # Không cho văn bản nhập tay tạo thêm token điều khiển hoặc token ảnh.
            messages = [
                {"role": "system", "content": INSTRUCTION},
                {"role": "query", "content": query.replace("<|", "< |")},
                {"role": "document", "content": [{"type": "image"}]},
            ]
            prompt = self.tokenizer.apply_chat_template(
                messages, chat_template=self.template, add_generation_prompt=True, tokenize=False,
            )
            return [self._score(prompt, path, max_pixels) for path in paths]


if __name__ == "__main__":
    print(download())
