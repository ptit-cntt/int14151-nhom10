"""Tiện ích dùng chung cho các script đánh giá: testset, retrieval metrics, MLflow, báo cáo."""

from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import get_settings, load_params  # noqa: E402

# Đưa cấu hình từ .env vào biến môi trường cho thư viện bên thứ ba (HF, MLflow)
_settings = get_settings()
if _settings.hf_home:
    os.environ.setdefault("HF_HOME", _settings.hf_home)
if _settings.mlflow_tracking_uri:
    os.environ.setdefault("MLFLOW_TRACKING_URI", _settings.mlflow_tracking_uri)

REPORTS_DIR = ROOT / "reports"
logger = logging.getLogger("eval")


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    for noisy in ("httpx", "chromadb", "urllib3", "sentence_transformers"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def load_testset(limit: int | None = None) -> list[dict[str, Any]]:
    path = ROOT / load_params()["evaluation"]["testset"]
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return rows[:limit] if limit else rows


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8"
    )


# ---------------- Retrieval metrics ----------------
def reciprocal_rank(retrieved_ids: list[str], relevant_ids: set[str]) -> float:
    for rank, chunk_id in enumerate(retrieved_ids, start=1):
        if chunk_id in relevant_ids:
            return 1.0 / rank
    return 0.0


def hit_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    return float(any(chunk_id in relevant_ids for chunk_id in retrieved_ids[:k]))


def ndcg_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int) -> float:
    gains = [
        1.0 / math.log2(rank + 1)
        for rank, chunk_id in enumerate(retrieved_ids[:k], start=1)
        if chunk_id in relevant_ids
    ]
    ideal = sum(1.0 / math.log2(rank + 1) for rank in range(1, min(len(relevant_ids), k) + 1))
    return sum(gains) / ideal if ideal else 0.0


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(q / 100 * (len(ordered) - 1))))
    return ordered[index]


# ---------------- MLflow (tùy chọn) ----------------
@contextlib.contextmanager
def mlflow_run(experiment: str, run_name: str) -> Iterator[Any]:
    """Log lên MLflow nếu có MLFLOW_TRACKING_URI; không có thì bỏ qua (không chặn thí nghiệm)."""
    uri = os.environ.get("MLFLOW_TRACKING_URI")
    if not uri:
        yield None
        return
    try:
        import mlflow

        mlflow.set_tracking_uri(uri)
        mlflow.set_experiment(experiment)
        mlflow.start_run(run_name=run_name)
    except Exception:  # noqa: BLE001 - MLflow lỗi không được làm hỏng thí nghiệm
        logger.warning("Không kết nối được MLflow tại %s, bỏ qua tracking", uri, exc_info=True)
        yield None
        return
    try:
        yield mlflow
    finally:
        mlflow.end_run()


def save_table(rows: list[dict[str, Any]], name: str, title: str) -> Path:
    """Lưu bảng kết quả ra CSV + Markdown trong reports/."""
    import pandas as pd

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    frame.to_csv(REPORTS_DIR / f"{name}.csv", index=False, encoding="utf-8")
    markdown = f"# {title}\n\n{frame.to_markdown(index=False, floatfmt='.4f')}\n"
    path = REPORTS_DIR / f"{name}.md"
    path.write_text(markdown, encoding="utf-8")
    return path


# ---------------- Relevance ----------------
_WORD = re.compile(r"\w+", re.UNICODE)
MIN_OVERLAP_RATIO = 0.6


def _words(text: str) -> set[str]:
    return {word.lower() for word in _WORD.findall(text)}


def is_relevant(document, sample: dict[str, Any]) -> bool:
    """Chunk truy xuất được coi là đúng nếu trùng chunk tham chiếu, hoặc cùng file và
    chứa >= 60% từ của reference context (chunk liền kề chồng lấn / overlap)."""
    meta = document.metadata
    if meta.get("chunk_id") == sample["reference_chunk_id"]:
        return True
    if meta.get("source") != sample["source"]:
        return False
    reference_words = _words(sample["reference_context"])
    if not reference_words:
        return False
    overlap = len(reference_words & _words(document.page_content)) / len(reference_words)
    return overlap >= MIN_OVERLAP_RATIO
