import argparse
import json
from pathlib import Path

from .cache import SemanticCache
from .embedding import Embedder
from .evaluate import eval_abstain, eval_answers, eval_cache, eval_rerank, eval_retrieval
from .index import Index
from .llm import llm_available
from .rag import RAG
from .rerank import RERANK_CANDIDATES, RERANK_MODEL, Reranker
from .retail_cli import add_retail_commands, run_retail

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "data" / "docs"
STORE = ROOT / "store"
GOLDEN = ROOT / "data" / "eval" / "golden.jsonl"
PAIRS = ROOT / "data" / "eval" / "cache_pairs.jsonl"


def _load(backend: str, k: int, cache: bool = False, threshold: float = 0.9, min_score: float = 0.0,
          *, store: Path = STORE, use_llm: bool | None = None, reranker=None):
    # Nạp chỉ mục bằng backend đã dùng khi build và trả cặp (bộ mã hóa, RAG).
    # Sau dấu *, tham số được truyền bằng tên, ví dụ store=Path("store/tfidf").
    emb = Embedder(backend=backend)
    idx = Index.load(store, emb)
    sc = SemanticCache(emb, threshold=threshold) if cache else None
    return emb, RAG(idx, emb, cache=sc, k=k, min_score=min_score, use_llm=use_llm, reranker=reranker)


def main(argv=None):
    # Khai báo cách đọc lệnh rồi chạy nhánh tương ứng. Khi argv=None, argparse đọc tham số terminal.
    # Test có thể truyền danh sách argv trực tiếp, ví dụ ["--backend", "tfidf", "build"].
    p = argparse.ArgumentParser(prog="trustrag")
    p.add_argument("--backend", default="sbert", choices=["sbert", "tfidf"])
    p.add_argument("--store", type=Path, default=STORE, help="thư mục lập hoặc nạp chỉ mục")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="chia chunk, embedding và lưu chỉ mục")
    b.add_argument("--max-chars", type=int, default=200)
    b.add_argument("--overlap", type=int, default=1)

    a = sub.add_parser("ask", help="hỏi một câu")
    a.add_argument("question")
    a.add_argument("-k", type=int, default=3)
    a.add_argument("--min-score", type=float, default=0.0)
    a.add_argument("--rerank", action="store_true", help="xếp lại 5 đoạn ứng viên bằng CrossEncoder")
    a.add_argument("--match-amount", action="store_true", help="ưu tiên quy định mua sắm khớp số tiền")

    e = sub.add_parser("eval-retrieval", help="đo recall@k và MRR")
    e.add_argument("--split", choices=["dev", "test"], help="chỉ đo trên tập đã chọn")
    e.add_argument("--show-misses", action="store_true")

    rerank = sub.add_parser("eval-rerank", help="so sánh recall@1 trước và sau khi xếp lại top 5")
    rerank.add_argument("--split", choices=["dev", "test"], default="dev")
    rerank.add_argument("--show", nargs="+", default=[], metavar="ID", help="in thứ hạng từng câu, ví dụ q15 q25")
    rerank.add_argument("--match-amount", action="store_true", help="kiểm tra thêm khoảng tiền sau CrossEncoder")

    sub.add_parser("eval-abstain", help="quét ngưỡng min_score để từ chối câu không có đáp án")

    answers = sub.add_parser("eval-answers", help="xuất câu trả lời và bằng chứng để chấm tay")
    answers.add_argument("--split", choices=["dev", "test"], default="dev")
    answers.add_argument("-k", type=int, default=3)
    answers.add_argument("--min-score", type=float, default=0.0)
    answers.add_argument("--rerank", action="store_true", help="xếp lại 5 đoạn ứng viên bằng CrossEncoder")
    answers.add_argument("--match-amount", action="store_true", help="ưu tiên quy định mua sắm khớp số tiền")
    answers.add_argument("--use-llm", action="store_true", help="gọi LLM để sinh câu trả lời")
    answers.add_argument("--output", type=Path, help="ghi báo cáo JSON vào tệp")

    c = sub.add_parser("eval-cache", help="quét ngưỡng semantic cache")
    c.add_argument("--c-fp", type=float, default=9.0)
    c.add_argument("--c-fn", type=float, default=1.0)

    # Gắn nhóm lệnh `retail` vào CLI chính. Cách đọc tham số của nhóm nằm trong retail_cli.py.
    add_retail_commands(sub.add_parser("retail", help="tra cứu và xử lý đổi trả với SQLite"))

    args = p.parse_args(argv)
    # Khi xếp lại top 5, có thể giữ ít hơn 5 đoạn nhưng không thể giữ nhiều hơn số ứng viên.
    if args.cmd in ("ask", "eval-answers") and args.rerank and not 1 <= args.k <= RERANK_CANDIDATES:
        p.error(f"--rerank yêu cầu -k từ 1 đến {RERANK_CANDIDATES}")
    if args.cmd in ("ask", "eval-answers") and args.match_amount and not args.rerank:
        p.error("--match-amount yêu cầu --rerank cho lệnh hỏi đáp")

    # Chuyển nhóm `retail` cho bộ điều phối riêng trước khi xử lý các lệnh RAG tài liệu.
    if args.cmd == "retail":
        return run_retail(args)

    if args.cmd == "build":
        # build tạo tệp chỉ mục để lần ask sau có thể nạp lại và tìm đoạn.
        emb = Embedder(backend=args.backend)
        idx = Index.build(DOCS, emb, max_chars=args.max_chars, overlap_sents=args.overlap)
        idx.save(args.store, emb)
        print(f"Đã lập chỉ mục {len(idx.chunks)} chunk -> {args.store}")

    elif args.cmd == "ask":
        # Dấu _ nhận phần của cặp trả về mà nhánh này bỏ qua. Ở đây chỉ cần đối tượng rag.
        _, rag = _load(args.backend, args.k, min_score=args.min_score, store=args.store,
                       reranker=Reranker(match_amount=args.match_amount) if args.rerank else None)
        out = rag.ask(args.question)
        print(json.dumps(out, ensure_ascii=False, indent=2))

    elif args.cmd == "eval-retrieval":
        _, rag = _load(args.backend, 5, store=args.store)
        res = eval_retrieval(rag, GOLDEN, show_misses=args.show_misses, split=args.split)
        for split, r in res.items():
            line = "  ".join(f"{k}={v:.2f}" for k, v in r.items() if k not in ("n", "misses"))
            print(f"[{split}] n={r['n']}  {line}")
            for m in r.get("misses", []):
                print(f"   - {m[0]} hạng={m[2]} top1={m[3]} | {m[1]}")

    elif args.cmd == "eval-abstain":
        _, rag = _load(args.backend, 3, store=args.store)
        print(f"{'min_score':>9} {'answered':>9} {'abstained':>10}")
        for r in eval_abstain(rag, GOLDEN, split="dev"):
            print(f"{r['min_score']:9.3f} {r['answered']:9.2f} {r['abstained']:10.2f}")
        print("\nChọn min_score trên tập dev, rồi báo cáo kết quả trên tập test.")

    elif args.cmd == "eval-rerank":
        _, rag = _load(args.backend, RERANK_CANDIDATES, store=args.store)
        report = eval_rerank(rag, Reranker(match_amount=args.match_amount), GOLDEN, split=args.split)
        n = report["n"]
        if not n:
            p.error(f"Tập {args.split} không có câu hỏi có đáp án để đo recall@1.")
        before, after = report["before_hits"], report["after_hits"]
        print(f"[{args.split}] backend={args.backend} top={RERANK_CANDIDATES} reranker={RERANK_MODEL}")
        if args.match_amount:
            print("Đang đối chiếu khoảng tiền trong quy định mua sắm sau CrossEncoder.")
        print(f"Recall@1 trước: {before}/{n} ({before / n:.2%}) | sau: {after}/{n} ({after / n:.2%})")
        for case in report["cases"]:
            if case["id"] in args.show:
                # Hạng là vị trí đầu tiên chứa câu bằng chứng. In cả thứ tự chunk để dễ đối chiếu.
                before_rank = case["before_rank"] or "ngoài top 5"
                after_rank = case["after_rank"] or "ngoài top 5"
                print(f"{case['id']} | hạng bằng chứng {before_rank} -> {after_rank} | {case['question']}")
                print(f"  trước: {', '.join(case['before_chunks'])}")
                print(f"  sau:   {', '.join(case['after_chunks'])}")

    elif args.cmd == "eval-answers":
        # Kiểm tra tham số trước khi nạp mô hình, rồi xuất báo cáo JSON ra tệp hoặc màn hình.
        if args.k < 1:
            p.error("eval-answers yêu cầu -k >= 1")
        if not -1 <= args.min_score <= 1:
            p.error("eval-answers yêu cầu --min-score trong [-1, 1]")
        if args.use_llm and not llm_available():
            p.error("--use-llm yêu cầu đặt ANTHROPIC_API_KEY")
        _, rag = _load(args.backend, args.k, min_score=args.min_score, store=args.store, use_llm=args.use_llm,
                       reranker=Reranker(match_amount=args.match_amount) if args.rerank else None)
        report = eval_answers(rag, GOLDEN, split=args.split)
        report.update(backend=args.backend, k=args.k, min_score=args.min_score, use_llm=args.use_llm)
        if args.rerank:
            report.update(reranker=RERANK_MODEL, candidate_k=RERANK_CANDIDATES)
        if args.match_amount:
            report["match_amount"] = True
        output = json.dumps(report, ensure_ascii=False, indent=2)
        if args.output:
            args.output.write_text(output + "\n", encoding="utf-8")
            print(f"Đã ghi báo cáo vào {args.output}")
        else:
            print(output)

    elif args.cmd == "eval-cache":
        emb = Embedder(backend=args.backend)
        Index.load(args.store, emb)  # nạp vectorizer nếu dùng tfidf
        res = eval_cache(emb, PAIRS, c_fp=args.c_fp, c_fn=args.c_fn)
        print(f"{'thr':>5} {'TP':>3} {'FP':>3} {'FN':>3} {'TN':>3} {'prec':>6} {'rec':>6} {'cost':>7}")
        for r in res["rows"]:
            print(f"{r['threshold']:5.2f} {r['tp']:3d} {r['fp']:3d} {r['fn']:3d} {r['tn']:3d} "
                  f"{r['precision']:6.2f} {r['recall']:6.2f} {r['cost']:7.1f}")
        b = res["best"]
        print(f"\nNgưỡng chi phí thấp nhất: {b['threshold']:.2f} (cost={b['cost']:.1f}, "
              f"c_fp={args.c_fp}, c_fn={args.c_fn})")
        if b["tp"] == 0:
            print("Lưu ý: ngưỡng này không bắt được cặp nào, nghĩa là với chi phí và mô hình embedding hiện tại "
                  "bật cache không có lời. Thử embedding sbert hoặc giảm c_fp.")


if __name__ == "__main__":
    # Chạy main khi gọi python -m trustrag.cli. Import module từ test chỉ nạp các định nghĩa.
    raise SystemExit(main())
