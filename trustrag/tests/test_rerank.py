import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np

from trustrag.evaluate import eval_rerank
from trustrag.index import Index
from trustrag.prompt import NO_INFO
from trustrag.rag import RAG
from trustrag.rerank import RERANK_MODEL, Reranker


def test_rerank_reorders_same_five_candidates_and_uses_winner(monkeypatch):
    # Dùng mô hình giả để kiểm tra thứ tự và giới hạn ứng viên mà test không cần tải trọng số.
    calls = []

    def predict(pairs, *, show_progress_bar):
        # Điểm đầu và điểm thứ hai bằng nhau để kiểm tra cách giữ thứ tự cũ khi hòa điểm.
        calls.append(pairs)
        return [0.2, 0.2, 0.1, 0.05, 0.9]

    def load_model(model, *, device):
        # Kiểm tra tên và thiết bị giống đường chạy thật, rồi thay phần suy luận bằng điểm cố định.
        assert (model, device) == (RERANK_MODEL, "cpu")
        return SimpleNamespace(predict=predict)

    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(CrossEncoder=load_model))
    texts = ["Đoạn một", "Đoạn hai", "Đoạn ba", "Đoạn bốn", "Bằng chứng đúng", "Đoạn ngoài top 5"]
    chunks = [{"id": str(i), "text": text} for i, text in enumerate(texts, 1)]
    # Vector câu hỏi là [1, 0]. Tọa độ đầu của mỗi vector đơn vị là điểm cosine theo thứ tự đã biết.
    cosines = np.array([0.9, 0.8, 0.7, 0.6, 0.5, 0.4])
    index = Index(chunks, np.column_stack((cosines, np.sqrt(1 - cosines ** 2))))
    embedder = SimpleNamespace(encode=lambda _: np.array([[1.0, 0.0]]))
    model = Reranker()
    rag = RAG(index, embedder, k=1, use_llm=False, min_score=0.85, reranker=model)
    row = {"id": "q15", "split": "dev", "question": "Câu hỏi", "evidence": texts[4]}

    with TemporaryDirectory(prefix="trustrag-rerank-") as directory:
        path = Path(directory) / "golden.jsonl"
        path.write_text(json.dumps(row), encoding="utf-8")
        report = eval_rerank(rag, model, path)
    assert (report["n"], report["before_hits"], report["after_hits"]) == (1, 0, 1)
    case = report["cases"][0]
    assert case["before_chunks"] == ["1", "2", "3", "4", "5"]
    assert case["after_chunks"] == ["5", "1", "2", "3", "4"]
    assert (case["before_rank"], case["after_rank"]) == (5, 1)
    assert calls == [[("Câu hỏi", text) for text in texts[:5]]]
    assert rag.k == 1

    # Ngưỡng vẫn dùng cosine 0.9 trước khi rerank. Đoạn thắng có cosine gốc 0.5 và là nguồn [1].
    result = rag.ask("Câu hỏi", include_context=True)
    assert result["answer"] == f"{texts[4]} [1]"
    assert result["sources"] == [{"id": "5", "score": 0.5}]
    assert [chunk["id"] for chunk in result["context"]] == ["5"]
    rag.min_score = 0.95
    assert rag.ask("Câu hỏi")["answer"] == NO_INFO
    assert len(calls) == 2
