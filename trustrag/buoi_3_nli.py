"""Thử bộ kiểm tra bằng chứng trên các cặp câu do người soạn bài chuẩn bị."""

import argparse

import torch

from bai_tap_nli import load_exercises
from trustrag.evidence_verifier import EvidenceVerifier


def main():
    """Chọn lượt, chạy model, sau đó mới đối chiếu nhãn chuẩn của buổi 1."""
    questions, exercises = load_exercises()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--luot", type=int, nargs="+", choices=range(1, len(exercises) + 1))
    parser.add_argument("--nguong", type=float, default=0.8, help="Ngưỡng thử nghiệm từ 0 đến 1")
    args = parser.parse_args()
    if not 0 <= args.nguong <= 1:
        parser.error("Ngưỡng phải nằm trong khoảng từ 0 đến 1.")
    selected = args.luot or range(1, len(exercises) + 1)
    torch.set_num_threads(min(4, torch.get_num_threads()))
    verifier = EvidenceVerifier()
    correct = 0
    for number in selected:
        qid, premise, hypothesis, key, _ = exercises[number - 1]
        result = verifier.verify(premise, hypothesis, args.nguong)
        print(f"\nLượt {number} ({qid}) | {questions[qid]}\nP | {premise}\nH | {hypothesis}")
        for name, score in result.scores.items():
            print(f"{name:15} {score:.3%}")
        # Buổi 1 dùng phím 1 cho entailment. Gộp hai nhãn còn lại thành False.
        expected = key == "1"
        print(f"Nhãn {result.label} | supported={result.supported} | chuẩn={expected}")
        if result.supported == expected:
            correct += 1
    print(f"\nNgưỡng {args.nguong:g} | đúng {correct}/{len(selected)} quyết định có/không.")
    print("Chỉ xét bằng chứng cho H. Chưa kiểm tra H có trả lời đúng câu hỏi hay không.")


if __name__ == "__main__":
    main()
