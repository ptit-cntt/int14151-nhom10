"""Chuyển đổi tài liệu bằng OnlyOffice (x2t) có sẵn trên máy dựng tài liệu.

x2t là converter đi kèm ONLYOFFICE Desktop Editors; cần file AllFonts.js do Desktop
Editors sinh ra để nhận font hệ thống (Times New Roman).
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

X2T = Path(
    os.environ.get(
        "ONLYOFFICE_X2T", r"C:\Program Files\ONLYOFFICE\DesktopEditors\converter\x2t.exe"
    )
)
ALL_FONTS = Path(
    os.environ.get(
        "ONLYOFFICE_ALLFONTS",
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "ONLYOFFICE/DesktopEditors/data/fonts/AllFonts.js",
    )
)
FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
PDF_FORMAT = 513  # AVS_OFFICESTUDIO_FILE_CROSSPLATFORM_PDF
TIMEOUT_SECONDS = 300


class ConversionError(RuntimeError):
    pass


def to_pdf(source: Path, target: Path | None = None) -> Path:
    """Xuất .docx/.pptx/.xlsx sang PDF; trả về đường dẫn PDF."""
    target = target or source.with_suffix(".pdf")
    if not X2T.exists() or not ALL_FONTS.exists():
        raise ConversionError(
            f"Không thấy OnlyOffice x2t ({X2T}) hoặc AllFonts.js ({ALL_FONTS}). "
            "Mở ONLYOFFICE Desktop Editors một lần để sinh font cache."
        )
    params = f"""<?xml version="1.0" encoding="utf-8"?>
<TaskQueueDataConvert>
  <m_sFileFrom>{escape(str(source.resolve()))}</m_sFileFrom>
  <m_sFileTo>{escape(str(target.resolve()))}</m_sFileTo>
  <m_nFormatTo>{PDF_FORMAT}</m_nFormatTo>
  <m_sAllFontsPath>{escape(str(ALL_FONTS))}</m_sAllFontsPath>
  <m_sFontDir>{escape(str(FONT_DIR))}</m_sFontDir>
  <m_bIsNoBase64>true</m_bIsNoBase64>
</TaskQueueDataConvert>"""
    with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as fh:
        fh.write(params)
        params_path = fh.name
    try:
        result = subprocess.run(
            [str(X2T), params_path], capture_output=True, text=True, timeout=TIMEOUT_SECONDS
        )
    finally:
        os.unlink(params_path)
    if result.returncode != 0 or not target.exists():
        raise ConversionError(f"x2t lỗi ({result.returncode}): {result.stderr[-500:]}")
    return target
