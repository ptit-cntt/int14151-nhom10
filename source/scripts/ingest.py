"""Ingest toàn bộ data/raw vào ChromaDB cho 1 hoặc nhiều embedding.

Usage:
    python scripts/ingest.py                      # embedding production
    python scripts/ingest.py --embedding bge-m3 phobert --reset
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from langchain_chroma import Chroma  # noqa: E402

from app.config import get_settings, header_titles, load_params  # noqa: E402
from app.rag.chunking import split_documents  # noqa: E402
from app.rag.loaders import load_directory  # noqa: E402
from app.rag.models import get_embeddings  # noqa: E402
from app.rag.pipeline import collection_name_for  # noqa: E402

BATCH_SIZE = 32
STATS_FILE_NAME = "index_stats.json"
logger = logging.getLogger("ingest")


def ingest(
    embedding_key: str,
    reset: bool,
    if_empty: bool = False,
    contextual_header: bool | None = None,
) -> dict[str, float]:
    settings = get_settings()
    rag = load_params()["rag"]
    if contextual_header is None:
        contextual_header = rag.get("contextual_header", False)
    stats_key = stats_key_for(embedding_key, contextual_header)
    documents = load_directory(settings.raw_dir, settings.processed_dir)
    chunks = split_documents(
        documents, rag["chunk_size"], rag["chunk_overlap"], header_titles(contextual_header)
    )
    unique = {chunk.metadata["chunk_id"]: chunk for chunk in chunks}
    store = Chroma(
        collection_name=collection_name_for(embedding_key, contextual_header),
        embedding_function=get_embeddings(embedding_key),
        persist_directory=str(settings.chroma_dir),
        collection_metadata={"hnsw:space": "cosine"},
    )
    if reset:
        store.reset_collection()
    elif if_empty and store._collection.count() > 0:
        # Dùng khi container khởi động: chỉ index lần đầu, không index lại mỗi lần restart
        logger.info("[%s] collection đã có dữ liệu, bỏ qua", stats_key)
        return _read_stats(settings.chroma_dir).get(
            stats_key, {"pages": 0, "chunks": store._collection.count(), "index_seconds": 0.0}
        )
    started = time.perf_counter()
    ids, items = list(unique), list(unique.values())
    for start in range(0, len(items), BATCH_SIZE):
        store.add_documents(items[start : start + BATCH_SIZE], ids=ids[start : start + BATCH_SIZE])
    elapsed = time.perf_counter() - started
    logger.info(
        "[%s] %d trang -> %d chunk, index %.1fs", stats_key, len(documents), len(items), elapsed
    )
    stats = {"pages": len(documents), "chunks": len(items), "index_seconds": elapsed}
    _write_stats(settings.chroma_dir, stats_key, stats)
    return stats


def stats_key_for(embedding_key: str, contextual_header: bool) -> str:
    return f"{embedding_key}+header" if contextual_header else embedding_key


def _read_stats(chroma_dir: Path) -> dict:
    path = chroma_dir / STATS_FILE_NAME
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_stats(chroma_dir: Path, embedding_key: str, stats: dict) -> None:
    """Lưu thời gian index để thí nghiệm so sánh không phải index lại mới có số liệu."""
    all_stats = _read_stats(chroma_dir)
    all_stats[embedding_key] = stats
    (chroma_dir / STATS_FILE_NAME).write_text(json.dumps(all_stats, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--embedding", nargs="*", default=None)
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--if-empty", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    keys = args.embedding or [load_params()["rag"]["embedding"]]
    for key in keys:
        ingest(key, args.reset, args.if_empty)


if __name__ == "__main__":
    main()
