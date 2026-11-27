"""Chia văn bản quy chế thành chunk, ưu tiên ranh giới "Chương" / "Điều".

Văn bản pháp quy Việt Nam có cấu trúc Chương > Điều > Khoản. Cắt theo Điều giúp
mỗi chunk mang trọn một quy định, đồng thời gắn metadata "article" để trích dẫn.
"""

from __future__ import annotations

import hashlib
import re

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

_ARTICLE_HEADING = re.compile(r"^\s*(Điều\s+\d+[a-z]?)\s*[.:]?\s*(.*)$", re.MULTILINE)
_SEPARATORS = ["\nChương ", "\nĐiều ", "\n\n", "\n", ". ", " ", ""]


def _find_article(text: str, fallback: str | None) -> str | None:
    match = _ARTICLE_HEADING.search(text)
    if not match:
        return fallback
    title = match.group(2).strip()
    return f"{match.group(1)}. {title}"[:120] if title else match.group(1)


def split_documents(
    documents: list[Document], chunk_size: int, chunk_overlap: int
) -> list[Document]:
    """Chunk danh sách trang; article được kế thừa giữa các trang liên tiếp cùng file."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=_SEPARATORS,
        keep_separator="start",
    )
    chunks: list[Document] = []
    current_article: dict[str, str | None] = {}
    for document in documents:
        source = document.metadata.get("source", "")
        for piece in splitter.split_documents([document]):
            article = _find_article(piece.page_content, current_article.get(source))
            current_article[source] = article
            piece.metadata["article"] = article or ""
            # ID ổn định theo nội dung -> ingest lại không tạo bản ghi trùng
            digest = hashlib.sha1(
                f"{source}|{piece.metadata.get('page')}|{piece.page_content}".encode()
            ).hexdigest()[:16]
            piece.metadata["chunk_id"] = f"{source}:{digest}"
            chunks.append(piece)
    return chunks
