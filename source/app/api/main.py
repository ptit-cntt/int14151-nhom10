"""FastAPI service cho DocQA: chat (thường + streaming), quản lý tài liệu, feedback."""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.feedback_store import FeedbackStore
from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    DocumentInfo,
    FeedbackRequest,
    IngestResponse,
)
from app.config import ROOT_DIR, Settings, get_settings, load_params
from app.monitoring import metrics
from app.rag.loaders import SUPPORTED_EXTENSIONS, UnsupportedDocumentError, load_document
from app.rag.models import get_chat_model, get_embeddings
from app.rag.pipeline import RagPipeline, is_refusal
from app.rag.prompts import load_prompt

logger = logging.getLogger("docqa.api")
_SAFE_FILENAME = re.compile(r"[^\w.\- ]", re.UNICODE)
_BYTES_PER_MB = 1024 * 1024


def build_pipeline(settings: Settings) -> RagPipeline:
    rag = load_params()["rag"]
    embedding_key = settings.rag_embedding or rag["embedding"]
    llm_key = settings.rag_llm or rag["llm"]
    pipeline = RagPipeline(
        embeddings=get_embeddings(embedding_key),
        llm=get_chat_model(llm_key, temperature=rag["temperature"]),
        prompt=load_prompt(settings.prompts_dir, rag["prompt_name"]),
        persist_dir=settings.chroma_dir,
        embedding_key=embedding_key,
        top_k=rag["top_k"],
        contextual_header=rag.get("contextual_header", False),
    )
    pipeline.llm_key = llm_key  # type: ignore[attr-defined]
    return pipeline


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    if not hasattr(app.state, "pipeline"):
        app.state.pipeline = build_pipeline(settings)
    if not hasattr(app.state, "feedback"):
        app.state.feedback = FeedbackStore(settings.data_dir / "feedback.db")
    metrics.INDEXED_CHUNKS.set(app.state.pipeline.count_chunks())
    yield


app = FastAPI(title="DocQA - Trợ lý tra cứu tài liệu nội bộ", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",")],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


@app.middleware("http")
async def record_http_metrics(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path", "unmatched")  # dùng template route để tránh nổ cardinality
    metrics.HTTP_REQUESTS.labels(request.method, path, response.status_code).inc()
    metrics.HTTP_LATENCY.labels(path).observe(time.perf_counter() - started)
    return response


def get_pipeline(request: Request) -> RagPipeline:
    return request.app.state.pipeline


def get_feedback_store(request: Request) -> FeedbackStore:
    return request.app.state.feedback


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    expected = get_settings().admin_token
    if not expected:
        raise HTTPException(503, "Chức năng quản trị chưa được cấu hình ADMIN_TOKEN")
    if not x_admin_token or not secrets.compare_digest(x_admin_token, expected):
        raise HTTPException(401, "Sai hoặc thiếu X-Admin-Token")


def _llm_key(pipeline: RagPipeline) -> str:
    return getattr(pipeline, "llm_key", "unknown")


# ---------------- Health & metrics ----------------
@app.get("/health")
@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
@app.get("/api/ready")
def ready(pipeline: RagPipeline = Depends(get_pipeline)) -> dict[str, object]:
    chunks = pipeline.count_chunks()
    if chunks == 0:
        raise HTTPException(503, "Vector store rỗng - cần chạy ingest")
    return {
        "status": "ready",
        "chunks": chunks,
        "llm": _llm_key(pipeline),
        "embedding": pipeline.embedding_key,
        "prompt_version": pipeline.prompt.version,
    }


@app.get("/metrics")
def prometheus_metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ---------------- Chat ----------------
def _observe_answer(llm: str, timings: dict[str, float], top_score: float | None, answer: str):
    for stage, value in timings.items():
        metrics.RAG_STAGE_LATENCY.labels(stage, llm).observe(value / 1000)
    if top_score is not None:
        metrics.RETRIEVAL_TOP_SCORE.observe(top_score)
    metrics.ANSWER_CHARS.observe(len(answer))
    metrics.RAG_QUESTIONS.labels(llm, "ok").inc()


@app.post("/api/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, pipeline: RagPipeline = Depends(get_pipeline)):
    llm = _llm_key(pipeline)
    try:
        result = await run_in_threadpool(pipeline.answer, body.question.strip())
    except Exception as error:
        metrics.RAG_QUESTIONS.labels(llm, "error").inc()
        logger.exception("Lỗi khi trả lời câu hỏi")
        raise HTTPException(502, "Mô hình ngôn ngữ đang bận hoặc lỗi, vui lòng thử lại") from error
    top = result.sources[0].score if result.sources else None
    _observe_answer(llm, result.timings_ms, top, result.answer)
    return ChatResponse(
        answer=result.answer,
        sources=[source.to_dict() for source in result.sources],
        timings_ms=result.timings_ms,
        llm=llm,
        embedding=pipeline.embedding_key,
        prompt_version=pipeline.prompt.version,
    )


@app.post("/api/chat/stream")
def chat_stream(body: ChatRequest, pipeline: RagPipeline = Depends(get_pipeline)):
    """NDJSON stream: {type: sources} -> nhiều {type: token} -> {type: done}."""
    llm = _llm_key(pipeline)
    started = time.perf_counter()
    try:
        sources, tokens = pipeline.stream(body.question.strip())
    except Exception as error:
        metrics.RAG_QUESTIONS.labels(llm, "error").inc()
        logger.exception("Lỗi retrieval")
        raise HTTPException(502, "Không truy xuất được tài liệu") from error
    retrieval_ms = (time.perf_counter() - started) * 1000

    def event_stream() -> Iterator[str]:
        yield (
            json.dumps(
                {
                    "type": "sources",
                    "sources": [s.to_dict() for s in sources],
                    "llm": llm,
                    "prompt_version": pipeline.prompt.version,
                },
                ensure_ascii=False,
            )
            + "\n"
        )
        parts: list[str] = []
        try:
            for token in tokens:
                parts.append(token)
                yield json.dumps({"type": "token", "text": token}, ensure_ascii=False) + "\n"
        except Exception:
            metrics.RAG_QUESTIONS.labels(llm, "error").inc()
            logger.exception("Lỗi khi stream câu trả lời")
            yield json.dumps({"type": "error", "message": "Mô hình gặp lỗi"}) + "\n"
            return
        total_ms = (time.perf_counter() - started) * 1000
        timings = {
            "retrieval": round(retrieval_ms, 1),
            "generation": round(total_ms - retrieval_ms, 1),
            "total": round(total_ms, 1),
        }
        answer = "".join(parts)
        _observe_answer(llm, timings, sources[0].score if sources else None, answer)
        # Nguồn đã gửi trước khi biết câu trả lời; báo giao diện ẩn đi nếu là câu từ chối
        done = {"type": "done", "timings_ms": timings, "refused": is_refusal(answer)}
        yield json.dumps(done) + "\n"

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")


# ---------------- Feedback ----------------
@app.post("/api/feedback", status_code=201)
def feedback(
    body: FeedbackRequest,
    pipeline: RagPipeline = Depends(get_pipeline),
    store: FeedbackStore = Depends(get_feedback_store),
) -> dict[str, int]:
    feedback_id = store.add(
        body.question,
        body.answer,
        body.rating,
        body.comment,
        _llm_key(pipeline),
        pipeline.prompt.version,
    )
    metrics.FEEDBACK.labels(body.rating).inc()
    return {"id": feedback_id}


# ---------------- Documents ----------------
@app.get("/api/documents", response_model=list[DocumentInfo])
def list_documents(pipeline: RagPipeline = Depends(get_pipeline)):
    return pipeline.list_sources()


def _safe_filename(name: str) -> str:
    cleaned = _SAFE_FILENAME.sub("_", Path(name).name).strip(" .")
    if not cleaned:
        raise HTTPException(400, "Tên file không hợp lệ")
    return cleaned


@app.post(
    "/api/documents",
    response_model=IngestResponse,
    status_code=201,
    dependencies=[Depends(require_admin)],
)
async def upload_document(file: UploadFile, pipeline: RagPipeline = Depends(get_pipeline)):
    settings = get_settings()
    filename = _safe_filename(file.filename or "")
    if Path(filename).suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise HTTPException(415, f"Chỉ hỗ trợ {', '.join(sorted(SUPPORTED_EXTENSIONS))}")
    max_bytes = load_params()["rag"]["max_upload_mb"] * _BYTES_PER_MB
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(413, "File vượt quá dung lượng cho phép")
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    target = settings.uploads_dir / filename
    target.write_bytes(content)
    try:
        documents = load_document(target, settings.processed_dir)
    except UnsupportedDocumentError as error:
        target.unlink(missing_ok=True)
        raise HTTPException(422, str(error)) from error
    rag = load_params()["rag"]
    pipeline.delete_source(filename)  # thay thế phiên bản cũ nếu upload lại
    chunks = await run_in_threadpool(
        pipeline.ingest, documents, rag["chunk_size"], rag["chunk_overlap"]
    )
    metrics.DOCUMENTS_INGESTED.inc()
    metrics.INDEXED_CHUNKS.set(pipeline.count_chunks())
    return IngestResponse(source=filename, pages=len(documents), chunks=chunks)


@app.delete("/api/documents/{source}", status_code=204, dependencies=[Depends(require_admin)])
def delete_document(source: str, pipeline: RagPipeline = Depends(get_pipeline)) -> Response:
    pipeline.delete_source(source)
    metrics.INDEXED_CHUNKS.set(pipeline.count_chunks())
    return Response(status_code=204)


# ---------------- Static web (chạy local / Docker) ----------------
# Trên production, web tĩnh được phục vụ bởi Cloudflare Pages; mount ở đây để
# chạy độc lập 1 container vẫn có giao diện. Mount sau cùng để không che route API.
_WEB_DIR = ROOT_DIR / "web"
if _WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=_WEB_DIR, html=True), name="web")
