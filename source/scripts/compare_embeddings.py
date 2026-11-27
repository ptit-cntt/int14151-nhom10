"""Thí nghiệm CLO1 (1/2): so sánh các embedding cho bài toán truy xuất tài liệu tiếng Việt.

Với mỗi embedding: index toàn bộ corpus vào 1 collection ChromaDB riêng, chạy truy vấn
cho mọi câu hỏi in-scope của testset và đo Hit@k, MRR, nDCG@5, latency, thời gian index.
Ngoài ChromaDB, embedding tốt nhất được đo thêm trên FAISS để so sánh tốc độ vector DB.

Usage:
    python scripts/compare_embeddings.py [--embeddings bge-m3 phobert] [--reindex]
"""

from __future__ import annotations

import argparse
import time

from eval_common import (
    hit_at_k,
    is_relevant,
    load_testset,
    logger,
    mlflow_run,
    ndcg_at_k,
    percentile,
    reciprocal_rank,
    save_table,
    setup_logging,
)
from ingest import ingest
from langchain_chroma import Chroma

from app.config import get_settings, load_params
from app.rag.models import get_embeddings
from app.rag.pipeline import collection_name_for

MAX_K = 5


def evaluate_retrieval(store, samples: list[dict], ks: list[int]) -> dict[str, float]:
    hits = {k: [] for k in ks}
    reciprocal_ranks, ndcgs, latencies = [], [], []
    for sample in samples:
        started = time.perf_counter()
        documents = store.similarity_search(sample["question"], k=MAX_K)
        latencies.append((time.perf_counter() - started) * 1000)
        # Đánh dấu chunk liên quan theo vị trí để tính các chỉ số xếp hạng
        flags = [is_relevant(document, sample) for document in documents]
        ranked_ids = [str(index) for index in range(len(documents))]
        relevant_ids = {str(index) for index, flag in enumerate(flags) if flag}
        if not relevant_ids:
            relevant_ids = {"__none__"}  # vẫn tính ideal DCG = 1 (có 1 chunk đúng trong corpus)
        for k in ks:
            hits[k].append(hit_at_k(ranked_ids, relevant_ids, k))
        reciprocal_ranks.append(reciprocal_rank(ranked_ids, relevant_ids))
        ndcgs.append(ndcg_at_k(ranked_ids, relevant_ids, MAX_K))
    count = len(samples)
    result = {f"hit@{k}": sum(values) / count for k, values in hits.items()}
    result.update(
        {
            "mrr": sum(reciprocal_ranks) / count,
            "ndcg@5": sum(ndcgs) / count,
            "query_p50_ms": percentile(latencies, 50),
            "query_p95_ms": percentile(latencies, 95),
        }
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--embeddings", nargs="*")
    parser.add_argument("--reindex", action="store_true")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    setup_logging()
    params = load_params()
    keys = args.embeddings or params["evaluation"]["candidate_embeddings"]
    ks = params["evaluation"]["retrieval_k"]
    samples = [row for row in load_testset(args.limit) if row["type"] == "in_scope"]
    settings = get_settings()
    rows = []
    for key in keys:
        logger.info("=== Embedding %s ===", key)
        index_stats = ingest(key, reset=args.reindex, if_empty=not args.reindex)
        embeddings = get_embeddings(key)
        store = Chroma(
            collection_name=collection_name_for(key),
            embedding_function=embeddings,
            persist_directory=str(settings.chroma_dir),
            collection_metadata={"hnsw:space": "cosine"},
        )
        dimension = len(embeddings.embed_query("kiểm tra số chiều"))
        metrics = evaluate_retrieval(store, samples, ks)
        row = {
            "embedding": key,
            "model": params["embeddings"][key]["model"],
            "dim": dimension,
            "chunks": store._collection.count(),
            "index_s": round(index_stats["index_seconds"], 1),
            **{name: round(value, 4) for name, value in metrics.items()},
        }
        rows.append(row)
        logger.info("%s", row)
        with mlflow_run("docqa-embedding-comparison", key) as mlflow:
            if mlflow:
                mlflow.log_params({"embedding": key, "model": row["model"], "dim": dimension})
                mlflow.log_metrics({k.replace("@", "_at_"): v for k, v in metrics.items()})
    rows.sort(key=lambda item: (item["mrr"], item["hit@5"]), reverse=True)
    path = save_table(
        rows, "embedding_comparison", f"So sánh Embedding ({len(samples)} câu hỏi in-scope)"
    )
    logger.info("Kết quả: %s - tốt nhất: %s", path, rows[0]["embedding"])


if __name__ == "__main__":
    main()
