import unicodedata

from langchain_core.documents import Document

from app.rag.chunking import split_documents
from app.rag.text_cleaning import clean_text


def _page(text: str, page: int = 1, source: str = "a.pdf") -> Document:
    return Document(page_content=text, metadata={"source": source, "page": page})


def test_clean_text_nfd_input_returns_nfc():
    decomposed = unicodedata.normalize("NFD", "Học viện")
    assert clean_text(decomposed) == unicodedata.normalize("NFC", "Học viện")


def test_clean_text_page_number_lines_removed():
    assert clean_text("Điều 1\n  12  \nNội dung") == "Điều 1\nNội dung"


def test_clean_text_code_fence_removed():
    assert clean_text("```markdown\nĐiều 2\n```") == "Điều 2"


def test_split_documents_article_metadata_attached():
    chunks = split_documents([_page("Điều 5. Thời gian học\nKhóa học kéo dài 4 năm.")], 200, 0)
    assert chunks[0].metadata["article"] == "Điều 5. Thời gian học"


def test_split_documents_article_inherited_by_next_page():
    pages = [
        _page("Điều 7. Học phí\nMức thu theo tín chỉ.", 1),
        _page("tiếp theo nội dung học phí trang sau", 2),
    ]
    chunks = split_documents(pages, 200, 0)
    assert chunks[-1].metadata["article"].startswith("Điều 7")


def test_split_documents_same_input_stable_ids():
    page = _page("Điều 1. A\nB", source="x.txt")
    first = split_documents([page], 100, 0)[0].metadata["chunk_id"]
    second = split_documents([page], 100, 0)[0].metadata["chunk_id"]
    assert first == second


def test_split_documents_chunk_starting_mid_article_keeps_previous_article():
    pages = [
        _page("Điều 16. Cảnh báo kết quả học tập\nNội dung điều 16 phần đầu.", 1),
        _page("tiếp nội dung điều 16 trên trang sau.\n**Điều 17.** Buộc thôi học\nNội dung.", 2),
    ]
    chunks = split_documents(pages, 500, 0)
    assert chunks[-1].metadata["article"].startswith("Điều 16")


def test_split_documents_markdown_bold_heading_parsed():
    chunks = split_documents([_page("**Điều 9.** Học phí\nMức thu theo tín chỉ.")], 200, 0)
    assert chunks[0].metadata["article"] == "Điều 9. Học phí"
