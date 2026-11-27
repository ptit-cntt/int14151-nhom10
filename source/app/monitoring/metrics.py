"""Prometheus metrics cho LLMOps: latency từng giai đoạn, lỗi, feedback, retrieval score."""

from prometheus_client import Counter, Gauge, Histogram

LATENCY_BUCKETS = (0.1, 0.25, 0.5, 1, 2, 4, 8, 15, 30, 60)

HTTP_REQUESTS = Counter(
    "docqa_http_requests_total", "Số HTTP request", ["method", "path", "status"]
)
HTTP_LATENCY = Histogram(
    "docqa_http_request_seconds", "Latency HTTP", ["path"], buckets=LATENCY_BUCKETS
)
RAG_STAGE_LATENCY = Histogram(
    "docqa_rag_stage_seconds",
    "Latency theo giai đoạn RAG (retrieval/generation/total)",
    ["stage", "llm"],
    buckets=LATENCY_BUCKETS,
)
RAG_QUESTIONS = Counter("docqa_questions_total", "Số câu hỏi", ["llm", "status"])
RETRIEVAL_TOP_SCORE = Histogram(
    "docqa_retrieval_top_score",
    "Relevance score của chunk tốt nhất (thấp = câu hỏi ngoài phạm vi tài liệu)",
    buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
)
ANSWER_CHARS = Histogram(
    "docqa_answer_chars", "Độ dài câu trả lời", buckets=(50, 100, 200, 400, 800, 1600)
)
FEEDBACK = Counter("docqa_feedback_total", "Feedback người dùng", ["rating"])
INDEXED_CHUNKS = Gauge("docqa_indexed_chunks", "Số chunk trong vector store")
DOCUMENTS_INGESTED = Counter("docqa_documents_ingested_total", "Số tài liệu ingest")
