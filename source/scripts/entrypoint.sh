#!/bin/sh
# Index corpus lần đầu (nếu collection rỗng) rồi chạy API.
set -e
python scripts/ingest.py --if-empty || echo "Cảnh báo: ingest thất bại, API vẫn khởi động"
exec uvicorn app.api.main:app --host 0.0.0.0 --port 8000 --workers "${UVICORN_WORKERS:-1}" \
    --proxy-headers --forwarded-allow-ips="*"
