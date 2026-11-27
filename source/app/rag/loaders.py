"""Đọc tài liệu PDF / DOCX / TXT thành danh sách Document (mỗi trang 1 Document).

PDF scan không có text layer sẽ lấy nội dung từ cache OCR
(data/processed/<stem>/page_XXX.txt) do scripts/ocr_scanned_pdfs.py tạo ra.
"""

from __future__ import annotations

import logging
from pathlib import Path

import docx2txt
import pymupdf
from langchain_core.documents import Document

from app.rag.text_cleaning import clean_text

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
MIN_PAGE_CHARS = 50  # dưới ngưỡng: trang không có text layer -> dùng OCR
MIN_CONTENT_CHARS = 20  # trang (sau làm sạch) ngắn hơn coi là trang trắng

logger = logging.getLogger(__name__)


class UnsupportedDocumentError(ValueError):
    """File có định dạng không hỗ trợ hoặc không trích xuất được nội dung."""


def _load_pdf(path: Path, processed_dir: Path | None) -> list[Document]:
    documents: list[Document] = []
    ocr_dir = processed_dir / path.stem if processed_dir else None
    with pymupdf.open(path) as pdf:
        for index, page in enumerate(pdf):
            page_number = index + 1
            text = page.get_text()
            method = "text-layer"
            if len(text.strip()) < MIN_PAGE_CHARS and ocr_dir:
                cached = ocr_dir / f"page_{page_number:03d}.txt"
                if cached.exists():
                    text, method = cached.read_text(encoding="utf-8"), "ocr"
            text = clean_text(text)
            if len(text) < MIN_CONTENT_CHARS:
                continue
            documents.append(
                Document(
                    page_content=text,
                    metadata={
                        "source": path.name,
                        "page": page_number,
                        "extraction": method,
                    },
                )
            )
    if not documents:
        raise UnsupportedDocumentError(f"{path.name}: không có text layer và chưa có cache OCR")
    return documents


def _load_docx(path: Path) -> list[Document]:
    text = clean_text(docx2txt.process(str(path)))
    return [Document(page_content=text, metadata={"source": path.name, "page": 1})]


def _load_text(path: Path) -> list[Document]:
    text = clean_text(path.read_text(encoding="utf-8", errors="replace"))
    return [Document(page_content=text, metadata={"source": path.name, "page": 1})]


def load_document(path: Path, processed_dir: Path | None = None) -> list[Document]:
    """Đọc 1 file; raise UnsupportedDocumentError nếu không hỗ trợ / rỗng."""
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise UnsupportedDocumentError(f"Định dạng không hỗ trợ: {suffix}")
    if suffix == ".pdf":
        documents = _load_pdf(path, processed_dir)
    elif suffix == ".docx":
        documents = _load_docx(path)
    else:
        documents = _load_text(path)
    documents = [doc for doc in documents if doc.page_content.strip()]
    if not documents:
        raise UnsupportedDocumentError(f"{path.name}: nội dung rỗng")
    return documents


def load_directory(directory: Path, processed_dir: Path | None = None) -> list[Document]:
    documents: list[Document] = []
    for path in sorted(directory.iterdir()):
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        try:
            documents.extend(load_document(path, processed_dir))
        except UnsupportedDocumentError as error:
            logger.warning("Bỏ qua %s", error)
    return documents
