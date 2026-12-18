"""Buổi 6. Sinh câu trả lời trên CPU từ một file GGUF có sẵn trên máy."""

import json
import re
from pathlib import Path

from .prompt import NO_INFO, SYSTEM_PROMPTS


MODEL_FILE = "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
MODEL_PATH = Path(__file__).resolve().parents[1] / "store" / "local-llm" / MODEL_FILE


def check_answer(text: str, source_count: int) -> str:
    """Kiểm tra số nguồn tồn tại. Kiểm tra này chưa chứng minh nội dung đúng."""
    text = text.strip()
    if text.startswith(NO_INFO):
        return NO_INFO
    # Ví dụ [2] hợp lệ khi có từ hai đoạn trở lên. Thiếu nguồn thì từ chối.
    refs = re.findall(r"\[(\d+)\]", text)
    if not refs or any(not 1 <= int(ref) <= source_count for ref in refs):
        return NO_INFO
    return text


class LocalLLM:
    """Dùng chung một model cho nhiều câu trong cùng tiến trình."""

    def __init__(self, prompt_style="base"):
        # Chỉ nạp trọng số khi câu hỏi đầu tiên vượt qua các điều kiện nghiệp vụ.
        self.model = None
        self.prompt_style = prompt_style

    def generate(self, prompt: str, source_count: int) -> str:
        """Luồng RAG chỉ trả đáp án đã kiểm tra, giữ nguyên giao diện buổi 6."""
        return self.inspect_generation(prompt, source_count, self.prompt_style)["answer"]

    def _load(self):
        """Dùng một bản Qwen cho cả viết lại câu hỏi và sinh đáp án."""
        if self.model is None:
            if not MODEL_PATH.is_file():
                raise FileNotFoundError(f"Thiếu {MODEL_PATH}. Xem phần Buổi 6 trong README.md.")
            from llama_cpp import Llama

            # n_ctx giới hạn tổng token đầu vào và đầu ra. n_gpu_layers=0 dùng CPU.
            self.model = Llama(model_path=str(MODEL_PATH), n_ctx=4096, n_threads=4,
                               n_threads_batch=4, n_gpu_layers=0, verbose=False)

    def structured(self, system: str, data: dict, schema: dict):
        """Buổi 11 dùng JSON Schema để giới hạn cách Qwen sinh dữ liệu."""
        self._load()
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]
        choice = self.model.create_chat_completion(
            messages=messages, temperature=0, max_tokens=96,
            response_format={"type": "json_object", "schema": schema},
        )["choices"][0]
        # JSON bị cắt hoặc sai cú pháp không được chuyển tới công cụ.
        if choice["finish_reason"] != "stop":
            return None
        try:
            return json.loads(choice["message"]["content"] or "")
        except json.JSONDecodeError:
            return None

    def rewrite(self, question, history):
        """Chỉ dùng các câu hỏi gần đây, không sao chép câu trả lời cũ làm nguồn."""
        self._load()
        context = "\n".join(t["standalone"][:400] for t in history[-3:] if t["standalone"])
        messages = [
            {"role": "system", "content": "Viết lại câu hỏi mới thành một câu hỏi độc lập bằng tiếng Việt. "
             "Dùng lịch sử chỉ để hiểu từ chỉ đối tượng. Giữ số liệu mới, không bịa dữ kiện. "
             "Không trả lời. Chỉ in câu hỏi kết thúc bằng dấu ? hoặc UNKNOWN nếu thiếu ngữ cảnh."},
            {"role": "user", "content": f"Lịch sử câu hỏi:\n{context}\nCâu hỏi mới:\n{question}"},
        ]
        choice = self.model.create_chat_completion(messages=messages, temperature=0, max_tokens=128)["choices"][0]
        text = (choice["message"]["content"] or "").strip()
        if choice["finish_reason"] == "length" or not text.endswith("?") or "UNKNOWN" in text:
            return ""
        return text

    def inspect_generation(self, prompt: str, source_count: int, style: str) -> dict:
        """Buổi 7 giữ cả đầu ra gốc để phân biệt model từ chối và Python chặn."""
        system = SYSTEM_PROMPTS[style]
        self._load()
        # Tin nhắn system định hướng cách trả lời. Tin nhắn user chứa dữ liệu của lần hỏi này.
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]
        # temperature=0 chọn token có điểm cao nhất. max_tokens giới hạn phần sinh mới.
        response = self.model.create_chat_completion(messages=messages, temperature=0, max_tokens=192)
        choice = response["choices"][0]
        raw = choice["message"]["content"] or ""
        answer = check_answer(raw, source_count)
        if choice["finish_reason"] == "length":
            answer, reason = NO_INFO, "length"
        elif raw.strip().startswith(NO_INFO):
            reason = "model_refusal"
        elif answer == NO_INFO:
            reason = "invalid_citation"
        else:
            reason = "format_ok"
        return {"raw": raw, "answer": answer, "reason": reason}
