"""Thí nghiệm CLO1 (2/2): so sánh các LLM trên cùng retriever (embedding tốt nhất).

Usage:
    python scripts/compare_llms.py [--llms llama3.1-8b gemini-flash] [--embedding bge-m3]
"""

from __future__ import annotations

import argparse
import json

from eval_common import (
    REPORTS_DIR,
    load_testset,
    logger,
    mlflow_run,
    save_table,
    setup_logging,
)
from ragas_eval import build_pipeline, generate_answers, score_with_ragas, summarize

from app.config import load_params

# Trọng số chọn mô hình: ưu tiên không bịa (faithfulness) và biết từ chối đúng lúc
SELECTION_WEIGHTS = {
    "faithfulness": 0.35,
    "answer_relevancy": 0.25,
    "refusal_accuracy": 0.20,
    "context_recall": 0.10,
    "context_precision": 0.10,
}
MAX_P95_LATENCY_MS = 20000  # ràng buộc trải nghiệm chat


def selection_score(summary: dict[str, float]) -> float:
    return sum(weight * summary[name] for name, weight in SELECTION_WEIGHTS.items())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llms", nargs="*")
    parser.add_argument("--embedding")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    setup_logging()
    params = load_params()
    evaluation = params["evaluation"]
    embedding_key = args.embedding or params["rag"]["embedding"]
    samples = load_testset(args.limit)
    rows = []
    for llm_key in args.llms or evaluation["candidate_llms"]:
        logger.info("=== LLM %s (embedding %s) ===", llm_key, embedding_key)
        pipeline = build_pipeline(llm_key, embedding_key)
        records = generate_answers(pipeline, samples, tag=f"llm_{llm_key}")
        frame = score_with_ragas(records, evaluation["judge_llm"], evaluation["judge_embedding"])
        summary = summarize(records, frame)
        summary["selection_score"] = selection_score(summary)
        row = {
            "llm": llm_key,
            "model": params["llms"][llm_key]["model"],
            **{k: round(v, 4) for k, v in summary.items()},
        }
        rows.append(row)
        logger.info("%s", row)
        (REPORTS_DIR / "runs" / f"llm_{llm_key}_scored.json").write_text(
            json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        with mlflow_run("docqa-llm-comparison", llm_key) as mlflow:
            if mlflow:
                mlflow.log_params({"llm": llm_key, "embedding": embedding_key, "n": len(samples)})
                mlflow.log_metrics(summary)
    eligible = [r for r in rows if r["latency_p95_ms"] <= MAX_P95_LATENCY_MS] or rows
    champion = max(eligible, key=lambda r: r["selection_score"])
    for row in rows:
        row["champion"] = "x" if row is champion else ""
    rows.sort(key=lambda r: r["selection_score"], reverse=True)
    path = save_table(
        rows, "llm_comparison", f"So sánh LLM (embedding {embedding_key}, {len(samples)} câu)"
    )
    logger.info("Kết quả: %s - champion: %s", path, champion["llm"])


if __name__ == "__main__":
    main()
