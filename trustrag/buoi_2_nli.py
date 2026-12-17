"""Buổi 2. Quan sát Transformer phân loại từng cặp câu của buổi 1 trên CPU."""

import argparse
import torch

from bai_tap_nli import load_exercises
from trustrag.evidence_verifier import load_model


# Phím bấm của buổi 1 khác chỉ số trong model. So sánh bằng tên nhãn.
GOLD = {"1": "entailment", "2": "contradiction", "3": "neutral"}


def predict(tokenizer, model, premise, hypothesis, detail):
    """Chỉ đưa P và H vào model. Câu hỏi và đáp án chuẩn nằm ngoài hàm này."""
    # 1. Tách hai câu thành token và tra ID. pt yêu cầu trả về tensor PyTorch.
    inputs = tokenizer(premise, hypothesis, return_tensors="pt")
    if detail:
        ids = inputs["input_ids"][0].tolist()
        print("Token     ", tokenizer.convert_ids_to_tokens(ids))
        print("ID        ", ids)
        print("Mask      ", inputs["attention_mask"][0].tolist())
        print("Kích thước đầu vào", tuple(inputs["input_ids"].shape))

    # 2. ** bung từ điển thành các tham số như input_ids=..., attention_mask=...
    # Không tính gradient vì ta chỉ dự đoán. [0] lấy hàng đầu tiên trong lô 1 cặp.
    with torch.inference_mode():
        logits = model(**inputs).logits[0]

    # 3. Chuẩn hóa điểm trên chiều nhãn. Tổng ba giá trị bằng 1 (xấp xỉ do làm tròn).
    probs = torch.softmax(logits, dim=-1)
    names = model.config.id2label
    if detail:
        print("ID  Nhãn              Logit    Softmax")
        for i in range(len(probs)):
            print(f"{i}   {names[i]:15} {logits[i]:7.3f}   {probs[i]:7.2%}")

    # 4. argmax trả vị trí điểm cao nhất. item chuyển tensor một phần tử thành số Python.
    best = probs.argmax().item()
    return names[best], probs[best].item()


def main():
    """Chạy cả bộ hoặc chọn từng lượt để xem dữ liệu trung gian."""
    questions, exercises = load_exercises()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--luot", type=int, nargs="+", choices=range(1, len(exercises) + 1),
                        help="Chọn một hoặc nhiều lượt để xem chi tiết, ví dụ --luot 2 4")
    args = parser.parse_args()
    selected = args.luot or range(1, len(exercises) + 1)
    torch.set_num_threads(min(4, torch.get_num_threads()))
    tokenizer, model = load_model()
    correct = 0
    for number in selected:
        # Danh sách Python bắt đầu từ 0, người học đếm từ 1.
        qid, premise, hypothesis, key, reason = exercises[number - 1]
        if args.luot:
            print(f"\nCâu hỏi gốc | {questions[qid]}\nP | {premise}\nH | {hypothesis}")
        label, score = predict(tokenizer, model, premise, hypothesis, bool(args.luot))
        expected = GOLD[key]
        if label == expected:
            correct += 1
        print(f"Lượt {number} ({qid}) | model {label} {score:.2%} | chuẩn {expected}")
        if args.luot:
            print("Giải thích nhãn chuẩn |", reason)
    print(f"Đúng {correct}/{len(selected)} lượt NLI. Đây là bài tập, chưa đo độ đúng của RAG.")


if __name__ == "__main__":
    main()
