"""Chia văn bản quy chế thành chunk, ưu tiên ranh giới "Chương" / "Điều".

Văn bản pháp quy Việt Nam có cấu trúc Chương > Điều > Khoản. Cắt theo Điều giúp
mỗi chunk mang trọn một quy định, đồng thời gắn metadata "article" để trích dẫn.
"""

from __future__ import annotations

import hashlib
import re

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

# Heading Điều có thể bị OCR bọc markdown: "**Điều 16.** Cảnh báo..." hoặc "## Điều 16"
_ARTICLE_HEADING = re.compile(r"^[\s#*]*(Điều\s+\d+[a-z]?)\s*[.:]?\s*\**\s*(.*)$", re.MULTILINE)
_SEPARATORS = ["\nChương ", "\nĐiều ", "\n\n", "\n", ". ", " ", ""]
_MAX_ARTICLE_CHARS = 120


def _format_article(match: re.Match[str]) -> str:
    title = match.group(2).strip(" *")
    return (f"{match.group(1)}. {title}" if title else match.group(1))[:_MAX_ARTICLE_CHARS]


def _resolve_article(text: str, inherited: str | None) -> tuple[str | None, str | None]:
    """Trả về (Điều của chunk, Điều đang hiệu lực sau chunk).

    Chunk được gán Điều đang hiệu lực tại ĐẦU chunk: nếu chunk mở đầu bằng heading thì
    lấy heading đó, ngược lại kế thừa từ chunk trước. Heading cuối cùng trong chunk trở
    thành Điều hiệu lực cho chunk kế tiếp.
    """
    matches = list(_ARTICLE_HEADING.finditer(text))
    if not matches:
        return inherited, inherited
    starts_with_heading = not text[: matches[0].start()].strip()
    article = _format_article(matches[0]) if starts_with_heading else inherited
    return article or _format_article(matches[0]), _format_article(matches[-1])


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
            article, current_article[source] = _resolve_article(
                piece.page_content, current_article.get(source)
            )
            piece.metadata["article"] = article or ""
            # ID ổn định theo nội dung -> ingest lại không tạo bản ghi trùng
            digest = hashlib.sha1(
                f"{source}|{piece.metadata.get('page')}|{piece.page_content}".encode()
            ).hexdigest()[:16]
            piece.metadata["chunk_id"] = f"{source}:{digest}"
            chunks.append(piece)
    return chunks
