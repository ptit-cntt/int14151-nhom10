"""Chạy pipeline RAG trên testset và chấm điểm bằng Ragas.

Chỉ số Ragas (LLM-as-a-judge):
- faithfulness: câu trả lời có bám ngữ cảnh truy xuất (không bịa) hay không
- answer_relevancy: câu trả lời có đúng trọng tâm câu hỏi
- context_precision: các chunk truy xuất có liên quan và được xếp hạng đúng
- context_recall: ngữ cảnh truy xuất có chứa đủ thông tin của đáp án chuẩn
Bổ sung: refusal_accuracy cho câu hỏi ngoài phạm vi, latency p50/p95.
"""

from __future__ import annotations

import time
import warnings
from typing import Any

from eval_common import REPORTS_DIR, logger, percentile, write_jsonl

from app.config import get_settings, load_params
from app.rag.models import get_chat_model, get_embeddings
from app.rag.pipeline import RagPipeline, is_refusal
from app.rag.prompts import load_prompt

RAGAS_METRIC_NAMES = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]


def build_pipeline(llm_key: str, embedding_key: str, prompt_ref: str = "production") -> RagPipeline:
    settings = get_settings()
    rag = load_params()["rag"]
    return RagPipeline(
        embeddings=get_embeddings(embedding_key),
        llm=get_chat_model(llm_key, temperature=rag["temperature"]),
        prompt=load_prompt(settings.prompts_dir, rag["prompt_name"], prompt_ref),
        persist_dir=settings.chroma_dir,
        embedding_key=embedding_key,
        top_k=rag["top_k"],
        contextual_header=rag.get("contextual_header", False),
    )


def generate_answers(pipeline: RagPipeline, samples: list[dict], tag: str) -> list[dict]:
    """Sinh câu trả lời cho testset; lỗi ở 1 câu không làm dừng cả thí nghiệm."""
    records = []
    for index, sample in enumerate(samples, start=1):
        started = time.perf_counter()
        try:
            result = pipeline.answer(sample["question"])
            answer, contexts, error = result.answer, result.contexts, None
        except Exception as exc:  # noqa: BLE001
            logger.warning("[%s] lỗi câu %s: %s", tag, sample["id"], exc)
            answer, contexts, error = "", [], str(exc)
        records.append(
            {
                **{k: sample[k] for k in ("id", "type", "question", "reference")},
                "answer": answer,
                "contexts": contexts,
                "latency_ms": round((time.perf_counter() - started) * 1000, 1),
                "error": error,
            }
        )
        if index % 10 == 0:
            logger.info("[%s] %d/%d câu", tag, index, len(samples))
    write_jsonl(REPORTS_DIR / "runs" / f"{tag}.jsonl", records)
    return records


def score_with_ragas(records: list[dict], judge_llm_key: str, judge_embedding_key: str):
    from langchain_core.globals import set_debug

    set_debug(False)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        from ragas import EvaluationDataset, RunConfig, evaluate
        from ragas.embeddings import LangchainEmbeddingsWrapper
        from ragas.llms import LangchainLLMWrapper
        from ragas.metrics import (
            AnswerRelevancy,
            ContextPrecision,
            ContextRecall,
            Faithfulness,
        )

    usable = [r for r in records if r["type"] == "in_scope" and r["answer"] and r["contexts"]]
    dataset = EvaluationDataset.from_list(
        [
            {
                "user_input": r["question"],
                "response": r["answer"],
                "retrieved_contexts": r["contexts"],
                "reference": r["reference"],
            }
            for r in usable
        ]
    )
    judge = LangchainLLMWrapper(get_chat_model(judge_llm_key, temperature=0))
    embeddings = LangchainEmbeddingsWrapper(get_embeddings(judge_embedding_key))
    result = evaluate(
        dataset,
        metrics=[
            Faithfulness(),
            AnswerRelevancy(strictness=1),
            ContextPrecision(),
            ContextRecall(),
        ],
        llm=judge,
        embeddings=embeddings,
        run_config=RunConfig(max_workers=8, timeout=180, max_retries=5),
        show_progress=True,
    )
    frame = result.to_pandas()
    unscored = [name for name in RAGAS_METRIC_NAMES if frame[name].isna().all()]
    if unscored:
        # Thường do judge hết quota/429: dừng hẳn thay vì ghi kết quả NaN như thật
        raise RuntimeError(f"Judge không chấm được chỉ số nào cho: {', '.join(unscored)}")
    for record, (_, row) in zip(usable, frame.iterrows(), strict=True):
        record["ragas"] = {name: _to_float(row.get(name)) for name in RAGAS_METRIC_NAMES}
    return frame


def _to_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number  # NaN -> None


def summarize(records: list[dict], frame) -> dict[str, float]:
    in_scope = [r for r in records if r["type"] == "in_scope"]
    out_scope = [r for r in records if r["type"] == "out_of_scope"]
    latencies = [r["latency_ms"] for r in records if not r["error"]]
    summary = {name: float(frame[name].mean(skipna=True)) for name in RAGAS_METRIC_NAMES}
    summary.update(
        {
            "refusal_accuracy": (
                sum(is_refusal(r["answer"]) for r in out_scope) / len(out_scope)
                if out_scope
                else 0.0
            ),
            # Câu in-scope mà model lại từ chối -> bỏ sót thông tin
            "false_refusal_rate": sum(is_refusal(r["answer"]) for r in in_scope)
            / max(1, len(in_scope)),
            "error_rate": sum(bool(r["error"]) for r in records) / max(1, len(records)),
            "latency_p50_ms": percentile(latencies, 50),
            "latency_p95_ms": percentile(latencies, 95),
            "answer_chars_avg": sum(len(r["answer"]) for r in in_scope) / max(1, len(in_scope)),
        }
    )
    return summary
