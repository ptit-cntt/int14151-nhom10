"""Làm sạch văn bản tiếng Việt trước khi chunk/embedding."""

from __future__ import annotations

import re
import unicodedata

_MULTI_SPACE = re.compile(r"[ \t ]+")
_MULTI_NEWLINE = re.compile(r"\n{3,}")
# Dòng chỉ chứa số trang, vd "12" hoặc "- 12 -"
_PAGE_NUMBER_LINE = re.compile(r"^-?\s*\d{1,3}\s*-?$")
# VLM đôi khi bọc output trong ```markdown ... ```
_CODE_FENCE = re.compile(r"^```[a-z]*\s*$", re.MULTILINE)


def clean_text(text: str) -> str:
    """Chuẩn hóa Unicode NFC (dấu tiếng Việt dựng sẵn), bỏ số trang, khoảng trắng thừa.

    NFC quan trọng vì PDF/OCR có thể sinh dấu tổ hợp (NFD), làm cùng một từ
    có 2 cách mã hóa khác nhau và giảm chất lượng embedding / tìm kiếm.
    """
    text = unicodedata.normalize("NFC", text)
    text = _CODE_FENCE.sub("", text)
    text = _MULTI_SPACE.sub(" ", text)
    lines = (line.strip() for line in text.splitlines())
    text = "\n".join(line for line in lines if not _PAGE_NUMBER_LINE.match(line))
    text = _MULTI_NEWLINE.sub("\n\n", text)
    return text.strip()
