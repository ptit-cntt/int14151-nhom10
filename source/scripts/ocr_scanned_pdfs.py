"""OCR các PDF dạng scan bằng Vision LLM chạy local (Ollama).

Văn bản quy chế PTIT công bố trên web đều là bản scan (không có text layer),
nên cần bước OCR trước khi đưa vào pipeline RAG. Kết quả được cache theo từng
trang trong data/processed/<tên file>/page_XXX.txt để có thể chạy lại (resume)
mà không OCR lại các trang đã xong.

Usage:
    python scripts/ocr_scanned_pdfs.py [--model qwen2.5vl:7b] [--dpi 150]
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import time
import urllib.request
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
OLLAMA_URL = "http://localhost:11434/api/chat"
OCR_PROMPT = (
    "Trích xuất nguyên văn toàn bộ văn bản tiếng Việt trong ảnh, giữ xuống "
    "dòng và cấu trúc Chương/Điều/Khoản. Bảng biểu trình bày dạng Markdown. "
    "Không thêm bình luận, không dịch."
)
MIN_TEXT_CHARS_PER_PAGE = 50  # Dưới ngưỡng này coi như trang không có text layer
REQUEST_TIMEOUT_SECONDS = 600
# Ảnh 150 DPI chiếm ~4k token; context 8k từng làm runner trả rỗng -> dùng 16k
OCR_CONTEXT_TOKENS = 16384
MIN_OCR_CHARS = 20

logger = logging.getLogger("ocr")


def has_text_layer(page: pymupdf.Page) -> bool:
    return len(page.get_text().strip()) >= MIN_TEXT_CHARS_PER_PAGE


def ocr_page_image(png_bytes: bytes, model: str) -> str:
    body = {
        "model": model,
        "stream": False,
        "options": {"temperature": 0, "num_ctx": OCR_CONTEXT_TOKENS},
        "messages": [
            {
                "role": "user",
                "content": OCR_PROMPT,
                "images": [base64.b64encode(png_bytes).decode()],
            }
        ],
    }
    request = urllib.request.Request(
        OLLAMA_URL,
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
        text = json.load(resp)["message"]["content"].strip()
    if len(text) < MIN_OCR_CHARS:
        # Không cache kết quả rỗng: để lần chạy sau OCR lại
        raise RuntimeError(f"OCR trả về quá ngắn ({len(text)} ký tự)")
    return text


def process_pdf(pdf_path: Path, model: str, dpi: int) -> None:
    out_dir = PROCESSED_DIR / pdf_path.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open(pdf_path)
    for index, page in enumerate(document):
        out_file = out_dir / f"page_{index + 1:03d}.txt"
        if out_file.exists():
            continue
        started = time.perf_counter()
        if has_text_layer(page):
            text, method = page.get_text(), "text-layer"
        else:
            png = page.get_pixmap(dpi=dpi).tobytes("png")
            try:
                text, method = ocr_page_image(png, model), "vlm-ocr"
            except Exception:  # noqa: BLE001 - log rồi bỏ qua trang, chạy lại sau
                logger.exception("OCR lỗi: %s trang %d", pdf_path.name, index + 1)
                continue
        out_file.write_text(text, encoding="utf-8")
        logger.info(
            "%s p%d/%d %s %.1fs",
            pdf_path.name,
            index + 1,
            document.page_count,
            method,
            time.perf_counter() - started,
        )
    meta = {"source": pdf_path.name, "pages": document.page_count, "ocr_model": model}
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen2.5vl:7b")
    parser.add_argument("--dpi", type=int, default=150)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    # Xử lý file nhỏ trước để sớm có dữ liệu cho các bước sau
    pdfs = sorted(RAW_DIR.glob("*.pdf"), key=lambda p: p.stat().st_size)
    for pdf_path in pdfs:
        process_pdf(pdf_path, args.model, args.dpi)


if __name__ == "__main__":
    main()
