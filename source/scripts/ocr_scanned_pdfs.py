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
import re
import time
import urllib.request
from collections import Counter
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
OLLAMA_URL = "http://localhost:11434/api/chat"
# Prompt tối giản: bản yêu cầu "giữ cấu trúc Chương/Điều/Khoản, bảng Markdown" khiến
# VLM tự bịa khung "Chương 1 / Điều 1 / Khoản 1" ở các trang biểu mẫu.
OCR_PROMPT = (
    "Trích xuất nguyên văn toàn bộ văn bản tiếng Việt trong ảnh, giữ xuống dòng, "
    "không thêm bình luận."
)
MIN_TEXT_CHARS_PER_PAGE = 50  # Dưới ngưỡng này coi như trang không có text layer
REQUEST_TIMEOUT_SECONDS = 600
# Ảnh 150 DPI chiếm ~4k token; context 8k từng làm runner trả rỗng -> dùng 16k
OCR_CONTEXT_TOKENS = 16384
MIN_OCR_CHARS = 20
MAX_OUTPUT_TOKENS = 3000  # một trang A4 ~ 1.500 token; vượt nhiều nghĩa là lặp vòng
MAX_ATTEMPTS = 2
MAX_LINE_REPEAT = 5  # một dòng (dài > 3 ký tự) lặp quá số lần này -> lặp vòng
MAX_PAGE_CHARS = 10000  # trang A4 dày đặc nhất trong corpus ~5.000 ký tự
MIN_LINES_FOR_RATIO = 10
MIN_CONTENT_LINE_RATIO = 0.4
_LETTER_WORD = re.compile(r"[^\W\d_]{3,}")
_STRUCTURE_WORDS = {"chương", "điều", "khoản", "mục", "phần"}
_SKELETON = re.compile(r"^\W*(Chương|Điều|Khoản)\s*\d+\W*$", re.MULTILINE)


class DegenerateOcrError(RuntimeError):
    """Output OCR rỗng, lặp vòng hoặc là khung cấu trúc bịa ra."""


def check_ocr_quality(text: str) -> None:
    """Raise DegenerateOcrError nếu output có dấu hiệu hỏng (không lưu cache)."""
    if len(text) < MIN_OCR_CHARS:
        raise DegenerateOcrError(f"quá ngắn ({len(text)} ký tự)")
    if len(text) > MAX_PAGE_CHARS:
        raise DegenerateOcrError(f"quá dài ({len(text)} ký tự) so với 1 trang A4")
    lines = [line.strip() for line in text.splitlines() if len(line.strip()) > 3]
    if lines:
        top_line, count = Counter(lines).most_common(1)[0]
        if count > MAX_LINE_REPEAT:
            raise DegenerateOcrError(f"lặp vòng: {top_line[:40]!r} x{count}")
    skeleton_lines = len(_SKELETON.findall(text))
    if lines and skeleton_lines / len(lines) > 0.3:
        raise DegenerateOcrError("khung Chương/Điều/Khoản không có nội dung")
    if len(lines) >= MIN_LINES_FOR_RATIO:
        content_lines = sum(1 for line in lines if _has_real_words(line))
        if content_lines / len(lines) < MIN_CONTENT_LINE_RATIO:
            raise DegenerateOcrError(f"ít nội dung thực ({content_lines}/{len(lines)} dòng)")


def _has_real_words(line: str) -> bool:
    """Dòng có ít nhất 2 từ thật (>= 3 chữ cái) ngoài các nhãn cấu trúc."""
    words = [w for w in _LETTER_WORD.findall(line) if w.lower() not in _STRUCTURE_WORDS]
    return len(words) >= 2


logger = logging.getLogger("ocr")


def has_text_layer(page: pymupdf.Page) -> bool:
    return len(page.get_text().strip()) >= MIN_TEXT_CHARS_PER_PAGE


def ocr_page_image(png_bytes: bytes, model: str, temperature: float = 0.0) -> str:
    body = {
        "model": model,
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_ctx": OCR_CONTEXT_TOKENS,
            "num_predict": MAX_OUTPUT_TOKENS,
            "repeat_penalty": 1.1,
        },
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
    check_ocr_quality(text)
    return text


def ocr_with_retry(png_bytes: bytes, model: str) -> str:
    """Thử lại với temperature > 0 để thoát vòng lặp sinh token tất định."""
    last_error: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            return ocr_page_image(png_bytes, model, temperature=0.2 * attempt)
        except DegenerateOcrError as error:
            last_error = error
    raise last_error or DegenerateOcrError("không rõ")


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
                text, method = ocr_with_retry(png, model), "vlm-ocr"
            except DegenerateOcrError as error:
                # Trang hỏng (thường là biểu mẫu, bảng kê trống): bỏ qua thay vì đưa rác vào RAG
                logger.warning("Bỏ trang %s p%d: %s", pdf_path.name, index + 1, error)
                continue
            except Exception:  # noqa: BLE001 - lỗi mạng/server: log rồi chạy lại sau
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


def purge_degenerate_cache() -> None:
    for cached in sorted(PROCESSED_DIR.glob("*/page_*.txt")):
        try:
            check_ocr_quality(cached.read_text(encoding="utf-8"))
        except DegenerateOcrError as error:
            logger.info("Xóa cache hỏng %s: %s", cached.relative_to(PROCESSED_DIR), error)
            cached.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen2.5vl:7b")
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--recheck", action="store_true", help="xóa cache hỏng rồi OCR lại")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    # Xử lý file nhỏ trước để sớm có dữ liệu cho các bước sau
    if args.recheck:
        purge_degenerate_cache()
    pdfs = sorted(RAW_DIR.glob("*.pdf"), key=lambda p: p.stat().st_size)
    for pdf_path in pdfs:
        process_pdf(pdf_path, args.model, args.dpi)


if __name__ == "__main__":
    main()
