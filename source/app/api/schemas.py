from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

MAX_QUESTION_CHARS = 1000


class ChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=MAX_QUESTION_CHARS)


class SourceOut(BaseModel):
    index: int
    source: str
    page: int | None
    article: str
    score: float
    snippet: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceOut]
    timings_ms: dict[str, float]
    llm: str
    embedding: str
    prompt_version: str


class FeedbackRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    answer: str = Field(min_length=1, max_length=20000)
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=2000)


class DocumentInfo(BaseModel):
    source: str
    chunks: int
    pages: int


class IngestResponse(BaseModel):
    source: str
    pages: int
    chunks: int
