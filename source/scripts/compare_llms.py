"""Thí nghiệm CLO1 (2/2): so sánh các LLM trên cùng retriever (embedding tốt nhất).

Usage:
    python scripts/compare_llms.py [--llms llama3.1-8b gemini-flash] [--embedding bge-m3]
    python scripts/compare_llms.py --reuse --rescore   # chấm lại model chưa có điểm
"""

from __future__ import annotations

import argparse
import json

import pandas as pd
from eval_common import (
    REPORTS_DIR,
    load_testset,
    logger,
    mlflow_run,
    read_jsonl,
    save_table,
    setup_logging,
)
from ragas_eval import (
    RAGAS_METRIC_NAMES,
    build_pipeline,
    generate_answers,
    score_with_ragas,
    summarize,
)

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
# Chênh lệch điểm dưới mức này nhỏ hơn sai số của giám khảo LLM giữa hai lần chấm
# (cùng cấu hình, faithfulness dao động khoảng 0,01) -> coi như hòa, chọn mô hình nhanh hơn
SCORE_TIE_TOLERANCE = 0.01


def selection_score(summary: dict[str, float]) -> float:
    return sum(weight * summary[name] for name, weight in SELECTION_WEIGHTS.items())


def pick_champion(rows: list[dict]) -> dict:
    """Chọn mô hình điểm cao nhất; các mô hình hòa điểm thì ưu tiên p95 thấp hơn."""
    eligible = [r for r in rows if r["latency_p95_ms"] <= MAX_P95_LATENCY_MS] or rows
    top_score = max(r["selection_score"] for r in eligible)
    tied = [r for r in eligible if top_score - r["selection_score"] < SCORE_TIE_TOLERANCE]
    return min(tied, key=lambda r: r["latency_p95_ms"])


def frame_from_records(records: list[dict]) -> pd.DataFrame:
    """Dựng lại bảng điểm Ragas từ các bản ghi đã chấm (record["ragas"])."""
    return pd.DataFrame([r["ragas"] for r in records if r.get("ragas")], columns=RAGAS_METRIC_NAMES)


def _load_scored(path) -> list[dict] | None:
    """Kết quả đã chấm để dùng lại; None nếu chưa có hoặc judge chưa chấm được câu nào."""
    if not path.exists():
        return None
    records = json.loads(path.read_text(encoding="utf-8"))
    has_scores = any(
        value is not None for record in records for value in (record.get("ragas") or {}).values()
    )
    return records if has_scores else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llms", nargs="*")
    parser.add_argument("--embedding")
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--reuse",
        action="store_true",
        help="Dùng lại kết quả đã chấm trong reports/runs nếu có (tránh gọi lại API tốn quota)",
    )
    parser.add_argument(
        "--rescore",
        action="store_true",
        help="Chấm Ragas lại từ câu trả lời đã sinh (reports/runs/llm_<key>.jsonl)",
    )
    args = parser.parse_args()
    setup_logging()
    params = load_params()
    evaluation = params["evaluation"]
    embedding_key = args.embedding or params["rag"]["embedding"]
    samples = load_testset(args.limit)
    rows = []
    for llm_key in args.llms or evaluation["candidate_llms"]:
        logger.info("=== LLM %s (embedding %s) ===", llm_key, embedding_key)
        scored_path = REPORTS_DIR / "runs" / f"llm_{llm_key}_scored.json"
        records = _load_scored(scored_path) if args.reuse else None
        is_reused = records is not None
        if is_reused:
            frame = frame_from_records(records)
            logger.info("Dùng lại %s", scored_path.name)
        else:
            answers_path = REPORTS_DIR / "runs" / f"llm_{llm_key}.jsonl"
            if args.rescore and answers_path.exists():
                records = read_jsonl(answers_path)
                logger.info("Chấm lại câu trả lời đã sinh trong %s", answers_path.name)
            else:
                pipeline = build_pipeline(llm_key, embedding_key)
                records = generate_answers(pipeline, samples, tag=f"llm_{llm_key}")
            frame = score_with_ragas(
                records, evaluation["judge_llm"], evaluation["judge_embedding"]
            )
        summary = summarize(records, frame)
        summary["selection_score"] = selection_score(summary)
        row = {
            "llm": llm_key,
            "model": params["llms"][llm_key]["model"],
            **{k: round(v, 4) for k, v in summary.items()},
        }
        rows.append(row)
        logger.info("%s", row)
        if is_reused:
            continue  # run đã có trên MLflow, không ghi trùng
        scored_path.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
        with mlflow_run("docqa-llm-comparison", llm_key) as mlflow:
            if mlflow:
                mlflow.log_params({"llm": llm_key, "embedding": embedding_key, "n": len(samples)})
                mlflow.log_metrics(summary)
    champion = pick_champion(rows)
    for row in rows:
        row["champion"] = "x" if row is champion else ""
    rows.sort(key=lambda r: r["selection_score"], reverse=True)
    path = save_table(
        rows, "llm_comparison", f"So sánh LLM (embedding {embedding_key}, {len(samples)} câu)"
    )
    logger.info("Kết quả: %s - champion: %s", path, champion["llm"])


if __name__ == "__main__":
    main()
