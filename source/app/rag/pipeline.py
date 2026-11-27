"""Đường ống RAG: ingest -> ChromaDB -> retrieve top-k -> prompt -> LLM -> trích dẫn."""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel

from app.config import header_titles
from app.rag.chunking import split_documents
from app.rag.prompts import PromptVersion

_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)
_COLLECTION_PREFIX = "docqa_"
_ADD_BATCH_SIZE = 64
_HEADER_SUFFIX = "_ctx"


REFUSAL_MARKERS = ("không tìm thấy thông tin", "không có thông tin")


def collection_name_for(embedding_key: str, contextual_header: bool = False) -> str:
    """Mỗi embedding (và mỗi kiểu chunk) 1 collection riêng: vector khác chiều/nội dung."""
    name = _COLLECTION_PREFIX + re.sub(r"[^a-zA-Z0-9_-]", "_", embedding_key)
    return name + _HEADER_SUFFIX if contextual_header else name


def is_refusal(answer: str) -> bool:
    """Câu trả lời là câu từ chối (prompt quy định câu cố định, mô hình có thể diễn đạt khác)."""
    lowered = answer.lower()
    return any(marker in lowered for marker in REFUSAL_MARKERS)


def strip_reasoning(text: str) -> str:
    return _THINK_BLOCK.sub("", text).strip()


@dataclass
class Source:
    index: int
    source: str
    page: int | None
    article: str
    score: float
    snippet: str

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class RagAnswer:
    answer: str
    sources: list[Source]
    timings_ms: dict[str, float] = field(default_factory=dict)
    contexts: list[str] = field(default_factory=list)


def format_context(documents: list[Document]) -> str:
    blocks = []
    for index, document in enumerate(documents, start=1):
        meta = document.metadata
        header = f"[{index}] {meta.get('source', '')} - trang {meta.get('page', '?')}"
        if meta.get("article"):
            header += f" - {meta['article']}"
        blocks.append(f"{header}\n{document.page_content}")
    return "\n\n".join(blocks)


class RagPipeline:
    def __init__(
        self,
        embeddings: Embeddings,
        llm: BaseChatModel,
        prompt: PromptVersion,
        persist_dir: Path,
        embedding_key: str,
        top_k: int = 4,
        contextual_header: bool = False,
    ) -> None:
        self.embeddings = embeddings
        self.llm = llm
        self.prompt = prompt
        self.top_k = top_k
        self.embedding_key = embedding_key
        self.contextual_header = contextual_header
        self.vectorstore = Chroma(
            collection_name=collection_name_for(embedding_key, contextual_header),
            embedding_function=embeddings,
            persist_directory=str(persist_dir),
            collection_metadata={"hnsw:space": "cosine"},
        )

    # ---------- Ingest ----------
    def ingest(self, documents: list[Document], chunk_size: int, chunk_overlap: int) -> int:
        chunks = split_documents(
            documents, chunk_size, chunk_overlap, header_titles(self.contextual_header)
        )
        unique = {chunk.metadata["chunk_id"]: chunk for chunk in chunks}
        ids, items = list(unique.keys()), list(unique.values())
        for start in range(0, len(items), _ADD_BATCH_SIZE):
            self.vectorstore.add_documents(
                items[start : start + _ADD_BATCH_SIZE],
                ids=ids[start : start + _ADD_BATCH_SIZE],
            )
        return len(items)

    def delete_source(self, source: str) -> None:
        self.vectorstore.delete(where={"source": source})

    def count_chunks(self) -> int:
        return self.vectorstore._collection.count()

    def list_sources(self) -> list[dict[str, Any]]:
        records = self.vectorstore.get(include=["metadatas"])
        stats: dict[str, dict[str, Any]] = {}
        for meta in records["metadatas"]:
            name = meta.get("source", "")
            entry = stats.setdefault(name, {"source": name, "chunks": 0, "pages": set()})
            entry["chunks"] += 1
            entry["pages"].add(meta.get("page"))
        return [
            {"source": e["source"], "chunks": e["chunks"], "pages": len(e["pages"])}
            for e in sorted(stats.values(), key=lambda item: item["source"])
        ]

    # ---------- Query ----------
    def retrieve(self, question: str, k: int | None = None) -> list[tuple[Document, float]]:
        # Chroma trả cosine distance; đổi sang similarity [0, 1] cho dễ diễn giải
        hits = self.vectorstore.similarity_search_with_score(question, k=k or self.top_k)
        return [(document, max(0.0, 1.0 - distance)) for document, distance in hits]

    @staticmethod
    def _to_sources(hits: list[tuple[Document, float]]) -> list[Source]:
        return [
            Source(
                index=index,
                source=document.metadata.get("source", ""),
                page=document.metadata.get("page"),
                article=document.metadata.get("article", ""),
                score=round(float(score), 4),
                snippet=document.page_content[:300],
            )
            for index, (document, score) in enumerate(hits, start=1)
        ]

    def _build_messages(self, question: str, documents: list[Document]):
        return self.prompt.to_template().format_messages(
            context=format_context(documents), question=question
        )

    def answer(self, question: str) -> RagAnswer:
        started = time.perf_counter()
        hits = self.retrieve(question)
        retrieved = time.perf_counter()
        documents = [document for document, _ in hits]
        response = self.llm.invoke(self._build_messages(question, documents))
        finished = time.perf_counter()
        answer = strip_reasoning(str(response.content))
        return RagAnswer(
            answer=answer,
            # Câu từ chối không dựa trên đoạn nào -> không hiển thị nguồn gây hiểu nhầm
            sources=[] if is_refusal(answer) else self._to_sources(hits),
            timings_ms={
                "retrieval": round((retrieved - started) * 1000, 1),
                "generation": round((finished - retrieved) * 1000, 1),
                "total": round((finished - started) * 1000, 1),
            },
            contexts=[document.page_content for document in documents],
        )

    def stream(self, question: str) -> tuple[list[Source], Iterator[str]]:
        """Trả về sources ngay (để UI hiển thị sớm) và iterator token câu trả lời."""
        hits = self.retrieve(question)
        documents = [document for document, _ in hits]
        messages = self._build_messages(question, documents)

        def token_iterator() -> Iterator[str]:
            inside_think = False
            for chunk in self.llm.stream(messages):
                text = str(chunk.content)
                # Lọc block <think> nếu model vẫn sinh reasoning
                if "<think>" in text:
                    inside_think = True
                if inside_think:
                    if "</think>" in text:
                        inside_think = False
                        text = text.split("</think>", 1)[1]
                    else:
                        continue
                if text:
                    yield text

        return self._to_sources(hits), token_iterator()
