"""Chấm một hoặc nhiều báo cáo eval-answers có sẵn. Không gọi lại Qwen."""

import argparse
import json
from pathlib import Path

from trustrag.evidence_verifier import EvidenceVerifier, MODEL
from trustrag.rag_metrics import score_case, summarize


ROOT = Path(__file__).resolve().parent
STORE = ROOT / "store"
GRADES = ROOT / "data/eval/buoi9-grades.json"


def load_grades(path):
    """Khóa chứa nguyên văn đầu ra để không chấm nhầm phiên bản khi đổi prompt."""
    grades = {}
    for g in json.loads(path.read_text(encoding="utf-8")):
        if not all(isinstance(g[key], bool) for key in ("relevant", "correct")):
            raise ValueError("Nhãn relevant và correct phải là true hoặc false.")
        key = (g["id"], g["question"], g["expected_answer"], g["answer"])
        if key in grades:
            raise ValueError(f"Trùng nhãn cho cùng câu trả lời {g['id']}.")
        grades[key] = {name: g[name] for name in ("relevant", "correct", "note")}
    return grades


def make_template(paths, target):
    """Tạo phiếu trống để người học tự chấm, không ghi đè phiếu đã có."""
    items = {}
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        for case in data["cases"]:
            if not case["abstained"]:
                row = {k: case[k] for k in ("id", "question", "expected_answer", "answer")}
                items[tuple(row.values())] = dict(row, relevant=None, correct=None, note="")
    # Chế độ x chỉ tạo file mới, bảo vệ công sức đã chấm lần trước.
    with target.open("x", encoding="utf-8") as out:
        json.dump(list(items.values()), out, ensure_ascii=False, indent=2)
    print("Số câu trả lời khác nhau cần chấm", len(items), "|", target)


def evaluate(report, grades, verifier, threshold):
    """Đọc các ca cùng một lần chạy. Không trộn dev, test hay hai cấu hình."""
    rows = []
    for case in report["cases"]:
        key = (case["id"], case["question"], case["expected_answer"], case["answer"])
        grade = None if case["abstained"] else grades.get(key)
        rows.append(score_case(case, verifier, threshold, grade))
    if not rows:
        raise ValueError("Báo cáo không có câu nào.")
    config = {k: v for k, v in report.items() if k not in ("cases", "summary")}
    return {"config": config, **summarize(rows, report["k"], verifier is not None), "cases": rows}


def show(result, ids):
    """In cả tử và mẫu, tránh hiểu nhầm 2/2 là kết quả của toàn bộ tập dev."""
    print(result["counts"])
    for name, m in result["metrics"].items():
        value = "N/A" if m["value"] is None else f"{m['value']:.2%}"
        print(f"{name:25} {value:>8}   ({m['count']:.3g}/{m['total']})")
    print(f"Median {result['median_ms']:.1f} ms | P95 {result['p95_ms']:.1f} ms")
    for row in result["cases"]:
        if row["id"] in ids:
            print(row["id"], row["decision"], "| hạng", row["rank"], "|", row["answer"])
            if row["grade"]:
                print("  Nhận xét |", row["grade"]["note"])
            for c in row["claims"]:
                print(" ", c["status"], "| nguồn hỗ trợ", c["supporting_chunk"], "|", c["claim"])


def main():
    """Dùng --nhanh để đọc chỉ số không cần transformer. --xem chỉ lọc phần chi tiết."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, nargs="+", default=[STORE / "buoi6-extract.json", STORE / "buoi6-local.json"])
    parser.add_argument("--output", type=Path, default=STORE / "buoi9-eval.json")
    parser.add_argument("--grades", type=Path, default=GRADES)
    parser.add_argument("--tao-phieu", type=Path, help="tạo phiếu chấm trống, không chạy model")
    parser.add_argument("--nhanh", action="store_true")
    parser.add_argument("--xem", nargs="+", default=[])
    parser.add_argument("--nguong", type=float, default=0.8)
    args = parser.parse_args()
    if args.tao_phieu:
        try:
            make_template(args.input, args.tao_phieu)
        except FileExistsError:
            parser.error("Phiếu đã tồn tại. Chọn tên khác để giữ lại điểm cũ.")
        return
    if args.output.resolve() in {p.resolve() for p in [*args.input, args.grades]}:
        parser.error("Chọn tệp kết quả khác tệp đầu vào.")
    if not 0 <= args.nguong <= 1:
        parser.error("Ngưỡng NLI phải từ 0 đến 1.")
    grades = load_grades(args.grades)
    verifier = None
    if not args.nhanh:
        import torch
        torch.set_num_threads(min(4, torch.get_num_threads()))
        verifier = EvidenceVerifier()
    output = {"model": MODEL if verifier else None, "threshold": args.nguong if verifier else None, "runs": []}
    for path in args.input:
        print("\n", path.name, flush=True)
        data = json.loads(path.read_text(encoding="utf-8"))
        result = evaluate(data, grades, verifier, args.nguong)
        show(result, args.xem)
        output["runs"].append({"file": path.name, **result})
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Đã lưu", args.output)


if __name__ == "__main__":
    main()
