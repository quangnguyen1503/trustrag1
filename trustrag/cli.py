import argparse
import json
from pathlib import Path

from .cache import SemanticCache
from .embedding import Embedder
from .evaluate import eval_abstain, eval_answers, eval_cache, eval_retrieval
from .index import Index
from .llm import llm_available
from .rag import RAG

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "data" / "docs"
STORE = ROOT / "store"
GOLDEN = ROOT / "data" / "eval" / "golden.jsonl"
PAIRS = ROOT / "data" / "eval" / "cache_pairs.jsonl"


def _load(backend: str, k: int, cache: bool = False, threshold: float = 0.9, min_score: float = 0.0,
          *, store: Path = STORE, use_llm: bool | None = None):
    emb = Embedder(backend=backend)
    idx = Index.load(store, emb)
    sc = SemanticCache(emb, threshold=threshold) if cache else None
    return emb, RAG(idx, emb, cache=sc, k=k, min_score=min_score, use_llm=use_llm)


def main(argv=None):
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

    e = sub.add_parser("eval-retrieval", help="đo recall@k và MRR")
    e.add_argument("--split", choices=["dev", "test"], help="chỉ đo trên tập đã chọn")
    e.add_argument("--show-misses", action="store_true")

    sub.add_parser("eval-abstain", help="quét ngưỡng min_score để từ chối câu không có đáp án")

    answers = sub.add_parser("eval-answers", help="xuất câu trả lời và bằng chứng để chấm tay")
    answers.add_argument("--split", choices=["dev", "test"], default="dev")
    answers.add_argument("-k", type=int, default=3)
    answers.add_argument("--min-score", type=float, default=0.0)
    answers.add_argument("--use-llm", action="store_true", help="gọi LLM để sinh câu trả lời")
    answers.add_argument("--output", type=Path, help="ghi báo cáo JSON vào tệp")

    c = sub.add_parser("eval-cache", help="quét ngưỡng semantic cache")
    c.add_argument("--c-fp", type=float, default=9.0)
    c.add_argument("--c-fn", type=float, default=1.0)

    args = p.parse_args(argv)

    if args.cmd == "build":
        emb = Embedder(backend=args.backend)
        idx = Index.build(DOCS, emb, max_chars=args.max_chars, overlap_sents=args.overlap)
        idx.save(args.store, emb)
        print(f"Đã lập chỉ mục {len(idx.chunks)} chunk -> {args.store}")

    elif args.cmd == "ask":
        _, rag = _load(args.backend, args.k, min_score=args.min_score, store=args.store)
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

    elif args.cmd == "eval-answers":
        if args.k < 1:
            p.error("eval-answers yêu cầu -k >= 1")
        if not -1 <= args.min_score <= 1:
            p.error("eval-answers yêu cầu --min-score trong [-1, 1]")
        if args.use_llm and not llm_available():
            p.error("--use-llm yêu cầu đặt ANTHROPIC_API_KEY")
        _, rag = _load(args.backend, args.k, min_score=args.min_score, store=args.store, use_llm=args.use_llm)
        report = eval_answers(rag, GOLDEN, split=args.split)
        report.update(backend=args.backend, k=args.k, min_score=args.min_score, use_llm=args.use_llm)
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
    main()
