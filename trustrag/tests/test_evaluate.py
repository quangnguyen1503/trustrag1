import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from trustrag import cli
from trustrag.prompt import NO_INFO


@pytest.fixture
def evaluation_workspace():
    # Fixture là phần chuẩn bị dữ liệu pytest tự truyền cho test. Dùng thư mục tạm riêng cho lần chạy.
    with TemporaryDirectory(prefix="trustrag-eval-") as directory:
        # yield đưa đường dẫn cho test dùng. Khối with dọn thư mục khi test chạy xong.
        yield Path(directory)


def test_evaluation_commands_filter_split_and_report_retrieved_evidence(evaluation_workspace, monkeypatch, capsys):
    # Dựng kho nhỏ rồi kiểm tra CLI lọc đúng tập và vẫn báo đoạn truy xuất khi RAG từ chối.
    docs = evaluation_workspace / "docs"
    docs.mkdir()
    evidence = "Nghỉ ốm từ 3 ngày liên tiếp phải nộp giấy xác nhận."
    (docs / "nghi_om.md").write_text(evidence, encoding="utf-8")

    rows = [
        {"id": "dev-1", "split": "dev", "question": "Nghỉ ốm cần nộp gì?", "evidence": evidence,
         "expected_answer": "Giấy xác nhận khi nghỉ ốm từ 3 ngày liên tiếp."},
        {"id": "dev-2", "split": "dev", "question": "Mở cửa hồ bơi lúc nào?", "answerable": False},
        {"id": "test-1", "split": "test", "question": "Nghỉ ốm cần nộp gì?", "evidence": evidence},
    ]
    golden = evaluation_workspace / "golden.jsonl"
    golden.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    # monkeypatch đổi đường dẫn chỉ trong ca này. capsys thu nội dung lệnh in ra để kiểm tra.
    monkeypatch.setattr(cli, "DOCS", docs)
    monkeypatch.setattr(cli, "GOLDEN", golden)
    base = ["--backend", "tfidf", "--store", str(evaluation_workspace / "index")]
    cli.main([*base, "build"])
    capsys.readouterr()

    cli.main([*base, "eval-retrieval", "--split", "test"])
    output = capsys.readouterr().out
    assert "[test] n=1" in output
    assert "[dev]" not in output

    # Dùng ngưỡng 1 để buộc từ chối dữ liệu thử. Khóa API giả giúp kiểm tra CLI mặc định vẫn trích đoạn.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    path = evaluation_workspace / "answers.json"
    cli.main([*base, "eval-answers", "--split", "dev", "--min-score", "1", "--output", str(path)])
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["split"] == "dev"
    assert report["use_llm"] is False
    assert report["summary"] == {
        "total": 2, "answerable": 1, "unanswerable": 1,
        "retrieved_evidence": 1, "answered_answerable": 0, "abstained_unanswerable": 1,
    }
    first, second = report["cases"]
    assert first["answer"] == NO_INFO
    assert first["sources"] == []
    assert first["evidence_rank"] == 1
    assert first["retrieved_chunks"][0]["text"] == evidence
    assert second["evidence_rank"] is None

    cli.main([*base, "eval-answers", "--split", "test", "--output", str(path)])
    # Dấu phẩy yêu cầu danh sách kết quả có đúng một mục khi gán vào biến case.
    case, = json.loads(path.read_text(encoding="utf-8"))["cases"]
    assert case["answer"] == f"{evidence} [1]"
    assert case["expected_answer"] is None
    assert case["sources"][0]["id"] == "nghi_om#0"
