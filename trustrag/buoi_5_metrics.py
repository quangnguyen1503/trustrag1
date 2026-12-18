"""Buổi 5. Đo quyết định trả lời/từ chối từ báo cáo đã chạy ở min_score=0."""

import argparse
import json
from pathlib import Path


STORE = Path(__file__).resolve().parent / "store"


def read_cases(filename, split):
    # Chỉ mô phỏng tăng ngưỡng khi còn đủ điểm của cả 5 ứng viên trước khi xếp lại.
    report = json.loads((STORE / filename).read_text(encoding="utf-8"))
    if (report["split"] != split or report["min_score"] != 0 or report["backend"] != "tfidf"
            or report["k"] != 5 or report.get("candidate_k") != 5 or report["use_llm"]
            or not report.get("match_amount") or not report.get("verify_meals")
            or report.get("nli_threshold") != 0.8):
        raise ValueError(f"Cần báo cáo {split} theo đúng cấu hình buổi 4.")
    cases = report["cases"]
    for case in cases:
        chunks = case["retrieved_chunks"]
        if len(chunks) != 5 and not case["abstained"]:
            raise ValueError("Thiếu điểm cosine để mô phỏng. Hãy chạy trực tiếp RAG.")
        # Sau rerank, phần tử đầu chưa chắc có cosine lớn nhất. Lấy max của cả 5.
        case["cosine"] = max((c["score"] for c in chunks), default=0)
    return cases


def classify(answerable, answered):
    # Dương tính = hệ thống trả lời. Nhãn chuẩn = tài liệu có câu trả lời.
    if answerable:
        return "TP" if answered else "FN"
    return "FP" if answered else "TN"


def evaluate(cases, threshold):
    # Tăng min_score chỉ có thể chặn thêm, không mở lại câu đã bị luật hoặc NLI chặn.
    groups = {"TP": [], "FP": [], "FN": [], "TN": []}
    for case in cases:
        answered = not case["abstained"] and case["cosine"] >= threshold
        group = classify(case["answerable"], answered)
        groups[group].append(case["id"])

    tp = len(groups["TP"])
    fp = len(groups["FP"])
    fn = len(groups["FN"])
    # Quy ước cho bài tập này là ghi 0 khi mẫu số bằng 0.
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0
    return dict(threshold=threshold, groups=groups, precision=precision, recall=recall, f1=f1)


def choose_threshold(rows):
    # Ưu tiên F1 cao, rồi Recall cao. Nếu vẫn hòa, chọn ngưỡng thấp nhất.
    return max(rows, key=lambda row: (row["f1"], row["recall"], -row["threshold"]))


def show(row):
    # In số lượng và mã câu lỗi để đối chiếu với báo cáo gốc.
    g = row["groups"]
    counts = " ".join(f"{len(g[key]):2}" for key in ("TP", "FP", "FN", "TN"))
    print(f"{row['threshold']:5.2f}  {counts}  {row['precision']:8.2%} {row['recall']:8.2%} "
          f"{row['f1']:8.2%}  FP={','.join(g['FP']) or '-'}  FN={','.join(g['FN']) or '-'}")


def inspect_nli(cases):
    # Chỉ minh họa cặp đầu tiên của từng câu. Không suy ra kết quả các đoạn chưa được chấm.
    print("\nĐiểm NLI ở lần kiểm tra đầu tiên, giữ min_score=0")
    for case in cases:
        checks = case.get("verification", {}).get("checks", [])
        if not checks:
            continue
        check = checks[0]
        score = check["scores"]["entailment"]
        print(f"{case['id']} | khớp phạm vi={check['scope_ok']} | entailment={score:.3%}")
        for t in (0.5, 0.8, 0.95, 0.999):
            passed = check["scope_ok"] and check["label"] == "entailment" and score >= t
            print(f"  {t:.3f} -> {'đạt' if passed else 'loại'}")


def main():
    # Chỉ dùng dev để chọn ngưỡng. Không tìm ngưỡng tốt nhất trên test.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nguong", nargs="+", type=float, default=[0, 0.25, 0.30, 0.33, 0.35, 0.40])
    parser.add_argument("--xem", nargs="+", default=["u01", "q15", "u02", "u05"])
    parser.add_argument("--test", action="store_true", help="đánh giá ngưỡng đã khóa trên test")
    args = parser.parse_args()
    if any(not 0 <= t <= 1 for t in args.nguong):
        parser.error("Ngưỡng phải từ 0 đến 1.")
    dev = read_cases("buoi4-sau.json", "dev")
    grid = [evaluate(dev, i / 100) for i in range(101)]
    best = choose_threshold(grid)
    chosen = best["threshold"]
    ties = [row["threshold"] for row in grid if row["f1"] == best["f1"]]
    print("DEV | Dương tính = trả lời. Chưa chấm nội dung câu trả lời.")
    print("Ngưỡng TP FP FN TN  Precision   Recall       F1")
    for threshold in sorted(set(args.nguong + [chosen])):
        show(evaluate(dev, threshold))
    print(f"Các ngưỡng cùng F1 cao nhất {ties}. Chọn {chosen:.2f}.")
    for case in dev:
        if case["id"] in args.xem:
            group = next(key for key, ids in best["groups"].items() if case["id"] in ids)
            print(f"{case['id']} | cosine={case['cosine']:.4f} | {group} | {case['question']}")
    inspect_nli(dev)
    if args.test:
        test = read_cases("buoi5-test.json", "test")
        print("\nTEST | So sánh mốc ban đầu với ngưỡng đã chọn trên dev")
        print("Ngưỡng TP FP FN TN  Precision   Recall       F1")
        show(evaluate(test, 0))
        show(evaluate(test, chosen))


if __name__ == "__main__":
    main()
