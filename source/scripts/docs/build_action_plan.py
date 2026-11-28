"""Điền mẫu Project_Action Plan.docx (Kế hoạch dự án) cho DocQA, xuất thêm PDF.

Usage:
    python scripts/docs/build_action_plan.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt

sys.path.insert(0, str(Path(__file__).resolve().parent))

import docx_kit as kit  # noqa: E402
from office import to_pdf  # noqa: E402
from report_data import (  # noqa: E402
    COURSE,
    COURSE_CODE,
    DEMO_URL,
    DOCS_DIR,
    MEMBERS,
    PROJECT_TITLE,
    REPO_URL,
    TEAM_NAME,
    TEMPLATES_DIR,
    week_range,
)

TEMPLATE = TEMPLATES_DIR / "Project_Action Plan.docx"
OUTPUT = DOCS_DIR / "Project_Action Plan.docx"
CELL_SIZE = 12

OBJECTIVES = [
    "Xây dựng web chatbot hỏi đáp quy chế, quy định của Học viện bằng tiếng Việt theo kiến "
    "trúc RAG; câu trả lời có trích dẫn văn bản, trang, Điều; từ chối khi tài liệu không có "
    "thông tin.",
    "So sánh định lượng 3 - 4 mô hình embedding (text-embedding-ada-002, BGE-M3, PhoBERT, "
    "multilingual-e5) và 3 - 4 LLM (Llama 3, Mistral, Qwen3, Gemini API) để chọn phương án "
    "tối ưu (CLO1).",
    "Xây dựng kiến trúc hoàn chỉnh với LangChain, ChromaDB/FAISS, đánh giá bằng Ragas; đóng "
    "gói container và có CI/CD (CLO2).",
    "Áp dụng LLMOps: prompt registry có phiên bản, đánh giá RAG tự động có quality gate, "
    "giám sát Prometheus/Grafana, triển khai tự động lên tên miền *.pages.dev.",
]
ABSTRACT = (
    "DocQA là trợ lý trả lời câu hỏi dựa trên tài liệu nội bộ. Văn bản quy chế (PDF scan, "
    "DOCX, TXT) được số hóa, chia đoạn theo cấu trúc Chương - Điều và lưu trong vector "
    "database. Khi người dùng đặt câu hỏi, hệ thống truy xuất các đoạn liên quan và yêu cầu "
    "LLM chỉ trả lời dựa trên các đoạn đó, kèm trích dẫn để người dùng kiểm chứng. Chất "
    "lượng được đo tự động bằng Ragas trên bộ kiểm thử cố định; hệ thống được vận hành theo "
    "quy trình LLMOps và công bố trên Internet."
)
METHODS = [
    "Dữ liệu: OCR văn bản scan bằng mô hình thị giác - ngôn ngữ (Qwen2.5-VL) có kiểm soát "
    "chất lượng; làm sạch, chia đoạn theo Chương - Điều, gắn siêu dữ liệu nguồn.",
    "RAG: LangChain + ChromaDB (FAISS để đối chiếu tốc độ); prompt yêu cầu bám ngữ cảnh và "
    "trích dẫn; API FastAPI có streaming; giao diện web tĩnh.",
    "Thực nghiệm: testset có đáp án chuẩn; so sánh embedding bằng Hit@k, MRR, nDCG; so sánh "
    "LLM bằng Ragas (faithfulness, answer relevancy, context precision/recall), tỉ lệ từ chối "
    "đúng và độ trễ; ghi nhận trên MLflow.",
    "LLMOps: Docker Compose, GitHub Actions (lint, test, build image, deploy, đánh giá Ragas "
    "hằng đêm), Prometheus/Grafana, triển khai Cloudflare Pages.",
]
DATA = [
    "Nguồn: các quy chế, quy định công khai trên cổng thông tin của Học viện Công nghệ Bưu "
    "chính Viễn thông (quy chế đào tạo tín chỉ, đào tạo từ xa, vừa làm vừa học, tuyển sinh "
    "2025 - 2026, văn bằng chứng chỉ, học liệu, chương trình đào tạo, chuẩn đầu ra tiếng Anh...).",
    "Thu thập: tải PDF bản gốc, ghi nguồn và ngày tải; số hóa bằng OCR vì văn bản là bản scan.",
    "Sử dụng: làm kho tri thức cho RAG; lấy mẫu đoạn văn để sinh bộ kiểm thử hỏi - đáp có đáp "
    "án chuẩn (rà soát thủ công) phục vụ so sánh mô hình và quality gate.",
]
OUTCOMES = [
    f"Web chatbot công khai tại {DEMO_URL}; mã nguồn tại {REPO_URL}.",
    "Hệ thống đánh giá RAG tự động; bảng so sánh mô hình và cấu hình được chọn có căn cứ.",
    "Kiến trúc LLMOps vận hành được; báo cáo, slide, README hướng dẫn sử dụng và triển khai.",
    "Lợi ích: sinh viên, cán bộ tra cứu quy định trong vài giây thay vì đọc hàng chục trang; "
    "giảm nhầm lẫn giữa các phiên bản văn bản; giảm tải giải đáp lặp lại cho phòng chức năng; "
    "quy trình áp dụng được cho các kho tài liệu nội bộ khác.",
]
SCHEDULE = [
    f"Tuần 1 ({week_range(1)}): phân tích yêu cầu, lập kế hoạch, thu thập và số hóa văn bản.",
    f"Tuần 2 ({week_range(2)}): làm sạch, chia đoạn, EDA, testset; pipeline RAG, API, giao diện.",
    f"Tuần 3 ({week_range(3)}): so sánh embedding và LLM, Ragas; Docker, giám sát, CI/CD.",
    f"Tuần 4 ({week_range(4)}): triển khai công khai, kiểm thử đầu cuối; báo cáo, slide, nộp sản phẩm.",
    "Chi tiết từng công việc, người phụ trách và tiến độ: xem tệp Project_Work Breakdown Structure.xlsx.",
]


def write_cell(cell, lines: list[str], bulleted: bool) -> None:
    """Ghi nội dung vào ô (xóa chữ mẫu), mỗi ý một đoạn; hàng tự co theo nội dung."""
    for height in cell._tc.getparent().xpath("./w:trPr/w:trHeight"):
        height.getparent().remove(height)
    for para in cell.paragraphs[1:]:
        kit.remove_paragraph(para)
    first = cell.paragraphs[0]
    first.clear()
    for index, line in enumerate(lines):
        para = first if index == 0 else cell.add_paragraph()
        fmt = para.paragraph_format
        # Dòng có URL căn trái để không bị giãn chữ
        fmt.alignment = WD_ALIGN_PARAGRAPH.LEFT if "http" in line else WD_ALIGN_PARAGRAPH.JUSTIFY
        fmt.space_after = Pt(3)
        fmt.line_spacing = 1.15
        if bulleted:
            fmt.left_indent = Cm(0.5)
            fmt.first_line_indent = Cm(-0.4)
        else:
            fmt.left_indent = Cm(0)
            fmt.first_line_indent = Cm(0)
        kit.add_rich_text(para, f"- {line}" if bulleted else line, size=CELL_SIZE)


def set_simple_cell(cell, text: str) -> None:
    write_cell(cell, text.split("\n"), bulleted=False)
    for para in cell.paragraphs:
        para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT


def soften_page_breaks(doc) -> None:
    """Đổi ngắt trang cứng giữa các bảng thành "bắt đầu trang mới".

    Ngắt cứng tạo trang trắng khi bảng phía trước vừa kín trang; pageBreakBefore thì không.
    """
    for para in doc.paragraphs:
        breaks = para._p.xpath('.//w:br[@w:type="page"]')
        if not breaks or para.text.strip():
            continue
        for br in breaks:
            br.getparent().remove(br)
        para.paragraph_format.page_break_before = True


def use_times_new_roman(doc) -> None:
    for style in doc.styles:
        if style.type == 1 and style.font is not None:  # paragraph style
            try:
                kit.set_font(style)
            except (AttributeError, ValueError):
                continue
    containers = [doc] + [cell for table in doc.tables for row in table.rows for cell in row.cells]
    for container in containers:
        for para in container.paragraphs:
            for run in para.runs:
                kit.set_font(run)


def main() -> None:
    doc = docx.Document(str(TEMPLATE))
    for para in doc.paragraphs:
        if para.text.strip() == "AI Course":
            kit.replace_in_paragraph(para, "AI Course", f"{COURSE} - {COURSE_CODE}")
    info, details, schedule = doc.tables[:3]
    leader = next(m for m in MEMBERS if m.is_leader)
    others = [m for m in MEMBERS if not m.is_leader]
    set_simple_cell(info.rows[1].cells[1], TEAM_NAME)
    set_simple_cell(
        info.rows[2].cells[1],
        f"Trưởng nhóm: {leader.name} ({leader.student_id})\n"
        + "Thành viên: "
        + ", ".join(f"{m.name} ({m.student_id})" for m in others),
    )
    set_simple_cell(info.rows[3].cells[1], PROJECT_TITLE)
    write_cell(info.rows[5].cells[0], OBJECTIVES, bulleted=True)
    write_cell(info.rows[7].cells[0], [ABSTRACT], bulleted=False)
    write_cell(info.rows[9].cells[0], METHODS, bulleted=True)
    write_cell(details.rows[1].cells[0], DATA, bulleted=True)
    write_cell(details.rows[3].cells[0], OUTCOMES, bulleted=True)
    write_cell(
        details.rows[5].cells[0],
        [
            f"{m.name} - {m.role}: {m.tasks}."
            for m in sorted(MEMBERS, key=lambda m: not m.is_leader)
        ],
        bulleted=True,
    )
    write_cell(schedule.rows[1].cells[0], SCHEDULE, bulleted=True)
    # Ô nhận xét của giáo viên để trống cho giảng viên ghi
    write_cell(schedule.rows[3].cells[0], ["", "", "", "", "", ""], bulleted=False)
    soften_page_breaks(doc)
    use_times_new_roman(doc)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    to_pdf(OUTPUT)
    print(f"Đã dựng {OUTPUT} và PDF")


if __name__ == "__main__":
    main()
