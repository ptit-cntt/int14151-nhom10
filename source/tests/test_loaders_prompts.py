import pymupdf
import pytest

from app.config import ROOT_DIR
from app.rag.loaders import UnsupportedDocumentError, load_document
from app.rag.prompts import PromptNotFoundError, load_prompt

PROMPTS_DIR = ROOT_DIR / "configs" / "prompts"


def test_load_document_txt_returns_single_page(tmp_path):
    path = tmp_path / "note.txt"
    path.write_text("Quy định nội bộ về nghỉ phép năm của nhân viên công ty.", encoding="utf-8")
    documents = load_document(path)
    assert len(documents) == 1 and documents[0].metadata["source"] == "note.txt"


def test_load_document_pdf_with_text_layer_extracts_pages(tmp_path):
    path = tmp_path / "doc.pdf"
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "Article 1. Students must register at least 14 credits.")
    pdf.save(path)
    assert load_document(path)[0].metadata["extraction"] == "text-layer"


def test_load_document_scanned_pdf_uses_ocr_cache(tmp_path):
    path = tmp_path / "scan.pdf"
    pdf = pymupdf.open()
    pdf.new_page()
    pdf.save(path)
    cache = tmp_path / "processed" / "scan"
    cache.mkdir(parents=True)
    (cache / "page_001.txt").write_text("Điều 1. Nội dung OCR từ bản scan quy chế.", "utf-8")
    documents = load_document(path, tmp_path / "processed")
    assert documents[0].metadata["extraction"] == "ocr"


def test_load_document_scanned_pdf_without_cache_raises(tmp_path):
    path = tmp_path / "scan.pdf"
    pdf = pymupdf.open()
    pdf.new_page()
    pdf.save(path)
    with pytest.raises(UnsupportedDocumentError):
        load_document(path, tmp_path / "processed")


def test_load_document_unsupported_extension_raises(tmp_path):
    path = tmp_path / "image.png"
    path.write_bytes(b"x")
    with pytest.raises(UnsupportedDocumentError):
        load_document(path)


def test_load_prompt_production_alias_resolves_version():
    prompt = load_prompt(PROMPTS_DIR, "rag_qa", "production")
    assert prompt.version.startswith("v") and "{context}" in prompt.human


def test_load_prompt_unknown_version_raises():
    with pytest.raises(PromptNotFoundError):
        load_prompt(PROMPTS_DIR, "rag_qa", "v999")
