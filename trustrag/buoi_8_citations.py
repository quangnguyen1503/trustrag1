"""Đọc lại đầu ra gốc buổi 7 và kiểm tra nguồn bằng NLI trên CPU."""

import argparse
import json
import re
from pathlib import Path

from trustrag.citation_audit import audit_answer, split_claims
from trustrag.evidence_verifier import EvidenceVerifier, MODEL


STORE = Path(__file__).resolve().parent / "store"


def saved_chunks(case):
    """Khôi phục đoạn nguồn từ prompt lúc sinh, tránh dùng nhầm index mới."""
    context = case["user_prompt"].split("\nTÀI LIỆU:\n", 1)[1].rsplit("\n\nCÂU HỎI:", 1)[0]
    rows = re.findall(r"^\[(\d+)\] \([^)]+\) (.+)$", context, re.MULTILINE)
    ids = case["source_ids"]
    if [int(n) for n, _ in rows] != list(range(1, len(ids) + 1)) or len(rows) != len(context.splitlines()):
        raise ValueError("Không khớp thứ tự nguồn trong prompt. Hãy kiểm tra báo cáo buổi 7.")
    return [{"id": key, "text": row[1]} for key, row in zip(ids, rows)]


def show(audit):
    """Hiển thị cả điểm entailment và nhãn cao nhất vì chúng có thể khác nhau."""
    print("Kết quả", audit["status"])
    for item in audit["claims"]:
        print(" ", item["status"], "|", item["claim"])
        for check in item["checks"]:
            print(f"    [{check['ref']}] {check.get('id', '')} {check['status']}", end="")
            if "scores" in check:
                print(f" | {check['label']} | entailment={check['scores']['entailment']:.3%}", end="")
            print()


def main():
    """Chỉ chạy NLI, không nạp Qwen và không gửi tài liệu ra mạng khi đã có model."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=STORE / "buoi7-ab.json")
    parser.add_argument("--output", type=Path, default=STORE / "buoi8-audit.json")
    parser.add_argument("--ids", nargs="+")
    parser.add_argument("--thu-nguon", action="store_true", help="thử cùng một câu với từng nguồn riêng")
    parser.add_argument("--nguong", type=float, default=0.8)
    args = parser.parse_args()
    if not 0 <= args.nguong <= 1 or args.input.resolve() == args.output.resolve():
        parser.error("Chọn ngưỡng từ 0 đến 1 và file đầu ra khác file đầu vào.")
    cases = json.loads(args.input.read_text(encoding="utf-8"))["cases"]
    if args.ids and not set(args.ids) <= {case["id"] for case in cases}:
        parser.error("ID không có trong báo cáo đầu vào.")

    import torch
    torch.set_num_threads(min(4, torch.get_num_threads()))
    verifier = EvidenceVerifier()
    report = {"model": MODEL, "threshold": args.nguong, "cases": []}
    for case in cases:
        if args.ids and case["id"] not in args.ids:
            continue
        chunks = saved_chunks(case)
        for style, run in case["runs"].items():
            # Phân tích raw để Python không biến lỗi thiếu nguồn thành câu từ chối.
            print(f"\n{case['id']} | {style} | buổi 7: {run['reason']}")
            audit = audit_answer(run["raw"], chunks, verifier, args.nguong)
            show(audit)
            report["cases"].append({"id": case["id"], "style": style, "question": case["question"],
                                    "raw": run["raw"], "old_reason": run["reason"], **audit})
        if args.thu_nguon:
            # Thí nghiệm đối chứng. Giữ nguyên câu đầu của base và thay số nguồn.
            first = next(split_claims(case["runs"]["base"]["raw"]), None)
            if first and first[1]:
                print("Thử đổi nguồn cho cùng một câu (dữ liệu mô phỏng)")
                for number in range(1, len(chunks) + 1):
                    sample = f"{first[0]} [{number}]."
                    audit = audit_answer(sample, chunks, verifier, args.nguong)
                    show(audit)
                    report.setdefault("experiments", []).append(
                        {"id": case["id"], "sample": sample, **audit})
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Đã lưu", args.output)


if __name__ == "__main__":
    main()
