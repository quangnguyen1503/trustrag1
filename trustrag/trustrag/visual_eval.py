"""Đánh giá retrieval qua HTTP bằng Recall@K, Precision@K, MRR và latency."""
import argparse
import asyncio
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

import httpx


async def evaluate(path, endpoint, k):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        raise ValueError("Evaluation dataset không có query nào.")
    recalls, precisions, reciprocal_ranks, latencies, filter_ok = [], [], [], [], []
    async with httpx.AsyncClient(timeout=120) as client:
        for row in rows:
            request = {"query": row["query"], "top_k": k, "filters": row.get("filters", {})}
            started = perf_counter()
            response = await client.post(endpoint, json=request)
            response.raise_for_status()
            latencies.append((perf_counter() - started) * 1000)
            hits = response.json()["results"]
            ids = [hit["asset_id"] for hit in hits]
            relevant = set(row["relevant_asset_ids"])
            found = relevant.intersection(ids)
            recalls.append(bool(found))
            precisions.append(len(found) / k)
            ranks = [ids.index(asset_id) + 1 for asset_id in relevant if asset_id in ids]
            reciprocal_ranks.append(1 / min(ranks) if ranks else 0)
            filters = request["filters"]
            def matches(hit):
                metadata = hit["metadata"]
                if filters.get("camera_ids") and metadata.get("camera_id") not in filters["camera_ids"]:
                    return False
                if filters.get("media_types") and hit["media_type"] not in filters["media_types"]:
                    return False
                if filters.get("tags") and not set(filters["tags"]).issubset(set(metadata.get("tags", []))):
                    return False
                timestamp = hit.get("captured_at")
                if timestamp and filters.get("captured_after") and timestamp < filters["captured_after"]:
                    return False
                if timestamp and filters.get("captured_before") and timestamp > filters["captured_before"]:
                    return False
                return True
            filter_ok.append(all(matches(hit) for hit in hits))
    ordered = sorted(latencies)
    p95 = ordered[max(0, int(0.95 * len(ordered) + 0.999) - 1)]
    return {"queries": len(rows), "k": k, "recall_at_k": mean(recalls),
            "precision_at_k": mean(precisions), "mrr": mean(reciprocal_ranks),
            "filter_pass_rate": mean(filter_ok), "latency_mean_ms": round(mean(latencies), 2),
            "latency_p95_ms": round(p95, 2)}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="trustrag-visual-eval")
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--endpoint", default="http://127.0.0.1:8020/visual/search")
    parser.add_argument("-k", type=int, default=5)
    args = parser.parse_args(argv)
    if args.k < 1:
        parser.error("k cần lớn hơn 0")
    print(json.dumps(asyncio.run(evaluate(args.dataset, args.endpoint, args.k)), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
