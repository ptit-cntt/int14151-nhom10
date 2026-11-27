"""Đánh giá RAG tự động cho cấu hình production + quality gate (dùng trong CI).

Exit code 1 nếu bất kỳ chỉ số nào dưới ngưỡng evaluation.thresholds (params.yaml).

Usage:
    python scripts/run_ragas.py --gate [--llm qwen3-8b] [--prompt-ref staging] [--limit 20]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime

from eval_common import REPORTS_DIR, load_testset, logger, mlflow_run, setup_logging
from ragas_eval import build_pipeline, generate_answers, score_with_ragas, summarize

from app.config import load_params


def check_gate(summary: dict[str, float], thresholds: dict[str, float]) -> list[str]:
    """Danh sách chỉ số không đạt; NaN hoặc thiếu chỉ số cũng tính là không đạt.

    So sánh NaN < ngưỡng luôn False, nếu không chặn thì judge lỗi (hết quota) vẫn PASS.
    """
    failures = []
    for name, minimum in thresholds.items():
        value = summary.get(name)
        if value is None or math.isnan(value):
            failures.append(f"{name}=NaN (judge không chấm được)")
        elif value < minimum:
            failures.append(f"{name}={value:.3f} < {minimum}")
    return failures


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm")
    parser.add_argument("--embedding")
    parser.add_argument("--prompt-ref", default="production")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--gate", action="store_true")
    args = parser.parse_args()
    setup_logging()
    params = load_params()
    evaluation = params["evaluation"]
    llm_key = args.llm or params["rag"]["llm"]
    embedding_key = args.embedding or params["rag"]["embedding"]
    pipeline = build_pipeline(llm_key, embedding_key, args.prompt_ref)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    records = generate_answers(pipeline, load_testset(args.limit), tag=f"ragas_{stamp}")
    frame = score_with_ragas(records, evaluation["judge_llm"], evaluation["judge_embedding"])
    summary = summarize(records, frame)
    failures = check_gate(summary, evaluation["thresholds"])
    report = {
        "timestamp": stamp,
        "llm": llm_key,
        "embedding": embedding_key,
        "prompt_version": pipeline.prompt.version,
        "samples": len(records),
        "summary": summary,
        "thresholds": evaluation["thresholds"],
        "gate_passed": not failures,
        "failures": failures,
    }
    out_dir = REPORTS_DIR / "ragas"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"report_{stamp}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "latest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with mlflow_run("docqa-ragas-ci", f"{llm_key}-{pipeline.prompt.version}") as mlflow:
        if mlflow:
            mlflow.log_params(
                {
                    "llm": llm_key,
                    "embedding": embedding_key,
                    "prompt_version": pipeline.prompt.version,
                }
            )
            mlflow.log_metrics(summary)
            mlflow.log_metric("gate_passed", float(not failures))
    logger.info("Tổng hợp: %s", json.dumps(summary, ensure_ascii=False))
    if failures:
        logger.error("QUALITY GATE FAIL: %s", "; ".join(failures))
        if args.gate:
            sys.exit(1)
    else:
        logger.info("QUALITY GATE PASS")


if __name__ == "__main__":
    main()
