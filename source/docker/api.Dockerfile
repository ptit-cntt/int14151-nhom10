# Image API DocQA: FastAPI + LangChain + ChromaDB (embedded). Không cài torch -
# embedding/LLM chạy qua Ollama (GPU host) hoặc API (OpenAI/Gemini).
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-api.txt .
RUN pip install -r requirements-api.txt

COPY app ./app
COPY configs ./configs
COPY scripts/ingest.py scripts/entrypoint.sh ./scripts/
COPY web ./web
# Corpus + cache OCR được đóng gói vào image để container tự index lần đầu
COPY data/raw ./data/raw
COPY data/processed ./data/processed

RUN useradd --create-home --uid 1000 docqa \
    && mkdir -p /app/data/chroma /app/data/uploads \
    && chown -R docqa:docqa /app/data \
    && sed -i 's/\r$//' scripts/entrypoint.sh && chmod +x scripts/entrypoint.sh
USER docqa

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD curl -fsS http://localhost:8000/health || exit 1

ENTRYPOINT ["./scripts/entrypoint.sh"]
