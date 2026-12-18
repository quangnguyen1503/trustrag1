"""Tạo trang HTML cục bộ từ kết quả buổi 9. Không chạy lại model."""

import argparse
import json
from html import escape
from pathlib import Path


def display(row):
    """Dùng thẻ details để mở từng ca và đối chiếu hai loại điểm."""
    grade = row["grade"]
    passed = row["decision"] == "TN" or (row["decision"] == "TP" and grade and grade["correct"] and grade["relevant"])
    state = "Đạt" if passed else "Chưa chấm" if row["decision"] == "TP" and not grade else "Cần xem lại"
    body = [f'<details><summary><b>{escape(row["id"])}</b> · {row["decision"]} · {state} — '
            f'{escape(row["question"])}</summary>',
            f'<p><b>TrustRAG</b> · {escape(row["answer"])}</p>',
            f'<p><b>Đáp án mẫu</b> · {escape(row["expected_answer"] or "N/A")}</p>',
            f'<p>Hạng bằng chứng {row["rank"] or "—"} · {row["latency_ms"]} ms</p>']
    if grade:
        body.append(f'<p><b>Nhận xét</b> · {escape(grade["note"])}</p>')
    for c in row["claims"]:
        body.append(f'<blockquote>{escape(c["claim"])}<br><b>NLI</b> · {c["status"]} · '
                    f'Đoạn hỗ trợ tìm được trong ngữ cảnh: {escape(c["supporting_chunk"] or "—")}')
        for p in c["checks"]:
            score = f'{p["scores"]["entailment"]:.2%}' if "scores" in p else "—"
            body.append(f'<p>[{p["ref"]}] · {escape(p.get("id", "Nguồn không hợp lệ"))} · '
                        f'Entailment {score}<br>{escape(p.get("premise", ""))}</p>')
        body.append("</blockquote>")
    return "".join(body) + "</details>"


def main():
    """Mỗi báo cáo có một bảng điểm và danh sách câu hỏi riêng."""
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path, nargs="?", default=Path(__file__).parent / "store/buoi9-eval.json")
    path = parser.parse_args().input
    report = json.loads(path.read_text(encoding="utf-8"))
    html = ['''<!doctype html><html lang="vi"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>TrustRAG · Buổi 9</title><style>
    body{background:#f1f5f9;color:#163249;font:16px/1.6 system-ui;margin:3% auto;width:min(94%,940px)}
    section,details{background:white;border-radius:12px;padding:12px 20px;margin:10px 0}
    section{margin-top:32px}summary{cursor:pointer}b,h2,a{color:#00675f}
    table{width:100%;border-collapse:collapse}td{padding:5px;border-bottom:1px solid #e3eaf2}
    td:first-child{overflow-wrap:anywhere}td:last-child{text-align:right;font-variant-numeric:tabular-nums}
    progress{accent-color:#07867c;width:100%}blockquote{border-left:3px solid #edaf52;margin:12px 0;padding:8px 14px;background:#fffbf4}
    </style><h1>TrustRAG · Bảng điểm buổi 9</h1>
    <p>Mở từng câu để đọc đáp án và kiểm tra nguồn. Trạng thái đạt dựa vào quyết định trả lời và điểm nội dung đã chấm.
    NLI là tín hiệu riêng, có thể cảnh báo nhầm khi cần tính toán.</p>''']
    for i, run in enumerate(report["runs"]):
        html.append(f'<a href="#r{i}">{escape(run["file"])}</a> &nbsp; ')
    for i, run in enumerate(report["runs"]):
        cfg = run["config"]
        html.append(f'<section id="r{i}"><h2>{escape(run["file"])}</h2>'
                    f'<p>{escape(cfg["split"])} · {len(run["cases"])} ca · min_score {cfg["min_score"]} · '
                    f'Median {run["median_ms"]:.1f} ms · P95 {run["p95_ms"]:.1f} ms</p><table>')
        for name, m in run["metrics"].items():
            value = m["value"]
            label = "N/A" if value is None else f'{value:.2%} ({m["count"]:g}/{m["total"]})'
            html.append(f'<tr><td>{escape(name)}</td><td><progress value="{value or 0}" max="1"></progress>'
                        f'</td><td>{label}</td></tr>')
        html.append("</table></section>")
        html.extend(display(row) for row in run["cases"])
    target = path.with_suffix(".html")
    if target.resolve() == path.resolve():
        parser.error("Hãy chọn file JSON.")
    target.write_text("".join(html) + "</html>", encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main()
