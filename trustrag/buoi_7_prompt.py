"""So sánh hai system prompt trên cùng dữ liệu đã truy xuất ở buổi 4."""

import argparse
import json
from pathlib import Path

from trustrag.local_llm import LocalLLM, MODEL_FILE
from trustrag.prompt import SYSTEM_PROMPTS, build_prompt


STORE = Path(__file__).resolve().parent / "store"


def compare(case, llm):
    # Chỉ đọc câu hỏi và các đoạn nguồn. Đáp án mẫu chỉ được thêm sau khi model trả lời.
    chunks = case["retrieved_chunks"]
    prompt = build_prompt(case["question"], chunks)
    runs = {}
    for style in SYSTEM_PROMPTS:
        runs[style] = llm.inspect_generation(prompt, len(chunks), style)
        print(style, runs[style]["reason"], "|", runs[style]["answer"], flush=True)
    return {"id": case["id"], "question": case["question"], "user_prompt": prompt,
            "source_ids": [c["id"] for c in chunks], "runs": runs,
            "expected_answer": case["expected_answer"]}


def main():
    # Cố định thứ tự chunk để không lẫn tác động của reranker với tác động của prompt.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ids", nargs="+", default=["q15", "q21", "u07", "q22"])
    parser.add_argument("--preview", action="store_true", help="xem đầu vào, không chạy Qwen")
    parser.add_argument("--output", type=Path, default=STORE / "buoi7-ab.json")
    args = parser.parse_args()
    data = json.loads((STORE / "buoi4-sau.json").read_text(encoding="utf-8"))
    cases = {row["id"]: row for row in data["cases"]}
    if not set(args.ids) <= cases.keys():
        parser.error("Chỉ chọn ID có trong báo cáo buoi4-sau.json")
    if args.preview:
        for name, system in SYSTEM_PROMPTS.items():
            print(name, system)
        for key in args.ids:
            print(build_prompt(cases[key]["question"], cases[key]["retrieved_chunks"]))
        return
    llm = LocalLLM()
    report = {"model": MODEL_FILE, "system_prompts": SYSTEM_PROMPTS, "cases": []}
    for key in args.ids:
        print(key, cases[key]["question"], flush=True)
        report["cases"].append(compare(cases[key], llm))
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Đã lưu", args.output)


if __name__ == "__main__":
    main()
