import sys

import pytest

from app.config import ROOT_DIR

sys.path.insert(0, str(ROOT_DIR / "scripts"))

from ocr_scanned_pdfs import DegenerateOcrError, check_ocr_quality  # noqa: E402

VALID_PAGE = (
    "Điều 4. Học phần và tín chỉ\n"
    "1. Học phần là tập hợp các hoạt động giảng dạy và học tập.\n"
    "2. Mỗi học phần có khối lượng từ 1 đến 4 tín chỉ."
)


def test_check_ocr_quality_valid_page_passes():
    check_ocr_quality(VALID_PAGE)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "| | | |\n" * 50,
        "Chương 1\n--------\nĐiều 1\n-------\nKhoản 1",
        "| Chương 1 | Điều 1 | Khoản 1 |\n"
        + "| 2 | 3 | 4 |\n" * 3
        + "| 5 | 6 | 7 |\n" * 3
        + "| a | b | c |\n" * 4,
        "x" * 12000,
    ],
    ids=["empty", "repeated-rows", "skeleton", "structure-table", "too-long"],
)
def test_check_ocr_quality_degenerate_output_raises(text):
    with pytest.raises(DegenerateOcrError):
        check_ocr_quality(text)
