"""Fixtures dùng fake embedding/LLM để test không cần Ollama hay API key."""

from __future__ import annotations

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from app.config import ROOT_DIR
from app.rag.pipeline import RagPipeline
from app.rag.prompts import load_prompt

SAMPLE_PAGES = [
    Document(
        page_content=(
            "Điều 4. Học phần và tín chỉ\n1. Mỗi học phần có khối lượng từ 1 đến 4 "
            "tín chỉ.\n2. Một tín chỉ bằng 15 tiết lý thuyết."
        ),
        metadata={"source": "quy_che.pdf", "page": 3},
    ),
    Document(
        page_content="Điều 10. Đăng ký học phần\nSinh viên đăng ký tối thiểu 14 tín chỉ.",
        metadata={"source": "quy_che.pdf", "page": 7},
    ),
]


@pytest.fixture
def pipeline(tmp_path) -> RagPipeline:
    rag = RagPipeline(
        embeddings=DeterministicFakeEmbedding(size=32),
        llm=FakeListChatModel(responses=["Mỗi học phần có từ 1 đến 4 tín chỉ [1]."]),
        prompt=load_prompt(ROOT_DIR / "configs" / "prompts", "rag_qa"),
        persist_dir=tmp_path / "chroma",
        embedding_key="fake",
        top_k=2,
    )
    rag.llm_key = "fake-llm"
    rag.ingest(SAMPLE_PAGES, chunk_size=500, chunk_overlap=50)
    return rag
