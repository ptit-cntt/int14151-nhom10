"""Dựng Báo cáo cuối khóa (.docx + .pdf) cho dự án DocQA.

- Trang bìa: dùng mẫu Project_Final Report_Bia.docx, thay thông tin nhóm.
- Thân báo cáo: bám cấu trúc mục của Project_Final Report.docx (1.1 - 6).
- Số liệu đọc từ source/reports/ (kết quả thực nghiệm), không nhập tay.
- Mục lục/danh mục: dựng 2 lượt - lượt 1 xuất PDF bằng OnlyOffice để lấy số trang
  thật của từng đề mục, lượt 2 điền số trang vào field TOC.

Usage:
    python scripts/docs/build_report.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import docx
import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))

import docx_kit as kit  # noqa: E402
from office import to_pdf  # noqa: E402
from report_data import (  # noqa: E402
    CLASS_GROUP,
    CLASS_NAME,
    COURSE,
    DEMO_URL,
    DOCS_DIR,
    DOCS_URL,
    FIGURES_DIR,
    LECTURER,
    MEMBERS,
    PLACE_DATE,
    PROJECT_TITLE,
    PROJECT_TITLE_LINES,
    REPO_URL,
    SCREENSHOTS_DIR,
    SLIDES_FILE,
    SOURCE_URL,
    TEAM_NAME,
    TEMPLATES_DIR,
    fmt,
    fmt_int,
    load_csv,
    load_json,
    load_params,
    pct,
    week_range,
)

COVER_TEMPLATE = TEMPLATES_DIR / "Project_Final Report_Bia.docx"
OUTPUT = DOCS_DIR / "Project_Final Report.docx"
TOC_PLACEHOLDER = "0"
COVER_BLANK_LINES_KEPT = 3  # số dòng trống giữ lại trước "Hà Nội, tháng ..." để bìa vừa 1 trang
P95_LIMIT_MS = 20_000  # trùng MAX_P95_LATENCY_MS trong scripts/compare_llms.py


# ============================================================
# Trang bìa
# ============================================================
def build_cover() -> docx.document.Document:
    doc = docx.Document(str(COVER_TEMPLATE))
    paragraphs = doc.paragraphs
    member_lines = [p for p in paragraphs if p.text.strip().startswith("- ")]
    for para in paragraphs:
        text = para.text
        if "HỆ THỐNG" in text and "(" in text:
            kit.replace_in_paragraph(para, text, "\n".join(PROJECT_TITLE_LINES))
        elif text.strip().startswith("Lớp học phần:"):
            kit.replace_in_paragraph(para, text.split(":", 1)[1], f" {CLASS_GROUP}")
        elif text.strip().startswith("Nhóm thực hiện:"):
            kit.replace_in_paragraph(para, text.split(":", 1)[1], f" {TEAM_NAME}")
        elif text.strip().startswith("Giảng viên hướng dẫn:"):
            kit.replace_in_paragraph(para, text.split(":", 1)[1].strip(), LECTURER)
        elif text.strip().startswith("Hà Nội"):
            kit.replace_in_paragraph(para, text.strip(), PLACE_DATE)
    # Danh sách thành viên: dùng dòng mẫu đầu tiên làm khuôn, trưởng nhóm đứng đầu
    ordered = sorted(MEMBERS, key=lambda m: not m.is_leader)
    lines = [
        f"- {m.name} - {m.student_id}" + (" (Trưởng nhóm)" if m.is_leader else "") for m in ordered
    ]
    anchor = member_lines[0]
    kit.replace_in_paragraph(anchor, anchor.text, lines[0])
    previous = anchor
    for line in lines[1:]:
        previous = kit.clone_paragraph_after(previous, line)
    for extra in member_lines[1:]:
        kit.remove_paragraph(extra)
    kit.configure_page(doc.sections[0])
    clear_headers_footers(doc.sections[0])
    fit_cover_on_one_page(doc)
    return doc


def clear_headers_footers(section) -> None:
    """Mẫu bìa còn sót header/footer của nhóm khác (tên môn, tên đề tài) -> xóa trắng."""
    parts = (
        section.header,
        section.footer,
        section.first_page_header,
        section.first_page_footer,
        section.even_page_header,
        section.even_page_footer,
    )
    for part in parts:
        for para in part.paragraphs:
            for run in para.runs:
                run.text = ""


def fit_cover_on_one_page(doc) -> None:
    """Mẫu bìa khổ Letter, lề hẹp; sang A4 lề 3 - 2 cm thì dòng "Hà Nội..." tràn sang trang 2.

    Bớt các dòng trống giữa danh sách thành viên và dòng địa điểm - thời gian.
    """
    paragraphs = doc.paragraphs
    date_index = next(i for i, p in enumerate(paragraphs) if p.text.strip() == PLACE_DATE)
    blanks = []
    for para in reversed(paragraphs[:date_index]):
        if para.text.strip():
            break
        blanks.append(para)
    for para in blanks[COVER_BLANK_LINES_KEPT:]:
        kit.remove_paragraph(para)


# ============================================================
# Nội dung
# ============================================================
class Report:
    def __init__(self, toc_pages: dict[str, str] | None = None) -> None:
        self.doc = build_cover()
        kit.setup_styles(self.doc)
        self.num = kit.Numbering()
        self.toc_pages = toc_pages or {}
        self.headings: list[tuple[int, str]] = []
        self.params = load_params()
        self.eda = load_json("eda_stats.json")
        self.emb = load_csv("embedding_comparison")
        self.vdb = load_csv("vector_db_comparison")
        self.llm = load_csv("llm_comparison")
        self.gate = load_json("ragas/latest.json")
        self.fig_list: list[str] = []
        self.tab_list: list[str] = []

    # ---------- helpers ----------
    def h1(self, text: str) -> None:
        self.num.next_chapter()
        kit.heading(self.doc, text, 1)
        self.headings.append((1, text))

    def h2(self, text: str) -> None:
        kit.heading(self.doc, text, 2)
        self.headings.append((2, text))

    def h3(self, text: str) -> None:
        kit.heading(self.doc, text, 3)
        self.headings.append((3, text))

    def p(self, text: str, **kwargs) -> None:
        kit.paragraph(self.doc, text, **kwargs)

    def ul(self, items: list[str], level: int = 1) -> None:
        kit.bullets(self.doc, items, level)

    def table(self, caption, header, rows, widths=None, numeric=None) -> None:
        kit.table(self.doc, self.num, caption, header, rows, widths, numeric)

    def figure(self, name: str, caption: str, width: float = 15.5, folder=FIGURES_DIR) -> None:
        path = folder / name
        if not path.exists():
            raise FileNotFoundError(f"Thiếu hình {path}")
        kit.figure(self.doc, self.num, path, caption, width)

    def page(self, text: str) -> str:
        return self.toc_pages.get(text, TOC_PLACEHOLDER)

    # ---------- phần mở đầu ----------
    def front_matter(self) -> None:
        kit.new_section(self.doc, "lowerRoman", 1)
        self.doc.add_paragraph("TÓM TẮT", style=kit.FRONT_TITLE_STYLE)
        best_llm = self.champion()
        best_emb = self.emb.iloc[0]
        self.p(
            "Báo cáo trình bày quá trình xây dựng DocQA - hệ thống trợ lý tự động trả lời câu "
            "hỏi dựa trên tài liệu nội bộ theo kiến trúc Retrieval-Augmented Generation (RAG), "
            "áp dụng cho bộ quy chế, quy định công khai của Học viện Công nghệ Bưu chính Viễn "
            f"thông. Kho tài liệu gồm {self.eda['documents']} văn bản ({self.eda['pages']} trang "
            "bản scan) được số hóa bằng mô hình thị giác - ngôn ngữ, làm sạch, chia đoạn theo "
            f"cấu trúc Chương - Điều thành {fmt_int(self.eda['chunks'])} chunk và lưu trong "
            "cơ sở dữ liệu vector ChromaDB."
        )
        self.p(
            "Nhóm thực hiện hai thí nghiệm so sánh mô hình trên bộ kiểm thử "
            f"{self.testset_in_scope()} câu hỏi có đáp án chuẩn và "
            f"{self.testset_out_scope()} câu hỏi ngoài phạm vi: (1) bốn mô hình embedding "
            "text-embedding-ada-002, BGE-M3, PhoBERT (vietnamese-bi-encoder) và "
            "multilingual-e5-base; (2) bốn mô hình ngôn ngữ lớn Llama 3.1 8B, Mistral 7B, "
            "Qwen3 8B và Gemini 2.5 Flash, chấm điểm tự động bằng Ragas. Kết quả: "
            f"BGE-M3 kết hợp contextual chunk header đạt MRR {fmt(best_emb['mrr'])}, "
            f"Hit@5 {fmt(best_emb['hit@5'])}; mô hình {best_llm['display']} được chọn với "
            f"faithfulness {fmt(best_llm['faithfulness'])}, answer relevancy "
            f"{fmt(best_llm['answer_relevancy'])}."
        )
        self.p(
            "Hệ thống được vận hành theo quy trình LLMOps: đóng gói Docker Compose, CI/CD bằng "
            "GitHub Actions, prompt registry có phiên bản trên MLflow, đánh giá Ragas tự động "
            "kèm quality gate, giám sát bằng Prometheus và Grafana. Giao diện chatbot được "
            f"triển khai công khai tại {DEMO_URL}; mã nguồn lưu tại {REPO_URL}."
        )
        self.p(
            "**Từ khóa:** RAG, LangChain, ChromaDB, Ragas, LLMOps, embedding tiếng Việt, "
            "hỏi đáp tài liệu.",
            indent=False,
        )
        kit.page_break(self.doc)

        self.doc.add_paragraph("MỤC LỤC", style=kit.FRONT_TITLE_STYLE)
        kit.toc_field(
            self.doc,
            'TOC \\o "1-3" \\h \\z \\u',
            [(level, text, self.page(text)) for level, text in self.planned_headings],
        )
        kit.page_break(self.doc)

        self.doc.add_paragraph("DANH MỤC HÌNH", style=kit.FRONT_TITLE_STYLE)
        kit.toc_field(
            self.doc,
            f'TOC \\h \\z \\t "{kit.FIGURE_STYLE},1"',
            [(2, text, self.page(text)) for text in self.planned_figures],
        )
        kit.page_break(self.doc)

        self.doc.add_paragraph("DANH MỤC BẢNG", style=kit.FRONT_TITLE_STYLE)
        kit.toc_field(
            self.doc,
            f'TOC \\h \\z \\t "{kit.TABLE_STYLE},1"',
            [(2, text, self.page(text)) for text in self.planned_tables],
        )
        kit.page_break(self.doc)

        self.doc.add_paragraph("DANH MỤC TỪ VIẾT TẮT", style=kit.FRONT_TITLE_STYLE)
        abbreviations = [
            ("API", "Application Programming Interface", "Giao diện lập trình ứng dụng"),
            (
                "CI/CD",
                "Continuous Integration / Continuous Delivery",
                "Tích hợp và triển khai liên tục",
            ),
            ("CTĐT", "", "Chương trình đào tạo"),
            ("EDA", "Exploratory Data Analysis", "Phân tích dữ liệu khám phá"),
            ("GPU", "Graphics Processing Unit", "Bộ xử lý đồ họa"),
            ("HNSW", "Hierarchical Navigable Small World", "Đồ thị tìm kiếm lân cận xấp xỉ"),
            ("LLM", "Large Language Model", "Mô hình ngôn ngữ lớn"),
            ("LLMOps", "Large Language Model Operations", "Vận hành hệ thống dùng LLM"),
            ("MRR", "Mean Reciprocal Rank", "Trung bình nghịch đảo thứ hạng"),
            (
                "nDCG",
                "normalized Discounted Cumulative Gain",
                "Độ lợi tích lũy chiết khấu chuẩn hóa",
            ),
            ("OCR", "Optical Character Recognition", "Nhận dạng ký tự quang học"),
            (
                "PTIT",
                "Posts and Telecommunications Institute of Technology",
                "Học viện Công nghệ Bưu chính Viễn thông",
            ),
            ("QĐ", "", "Quyết định"),
            ("RAG", "Retrieval-Augmented Generation", "Sinh văn bản tăng cường truy xuất"),
            ("VLM", "Vision-Language Model", "Mô hình thị giác - ngôn ngữ"),
        ]
        self.table_plain(["Từ viết tắt", "Tiếng Anh", "Ý nghĩa"], abbreviations, [2.6, 6.7, 6.7])

    def table_plain(self, header, rows, widths) -> None:
        """Bảng không đánh số (dùng ở phần mở đầu)."""
        grid = self.doc.add_table(rows=1 + len(rows), cols=len(header))
        grid.style = "Table Grid"
        for col, title in enumerate(header):
            kit._cell_text(grid.rows[0].cells[col], title, bold=True, align=1)
            kit._shade(grid.rows[0].cells[col], kit.HEADER_FILL)
        for r, values in enumerate(rows, start=1):
            for col, value in enumerate(values):
                kit._cell_text(grid.rows[r].cells[col], value)
        for row in grid.rows:
            for col, width in enumerate(widths):
                row.cells[col].width = kit.Cm(width)

    # ---------- dữ liệu dẫn xuất ----------
    def testset_in_scope(self) -> int:
        return int(self.eda["testset"].get("in_scope", 0))

    def testset_out_scope(self) -> int:
        return int(self.eda["testset"].get("out_of_scope", 0))

    LLM_NAMES = {
        "llama3.1-8b": "Llama 3.1 8B",
        "mistral-7b": "Mistral 7B",
        "qwen3-8b": "Qwen3 8B",
        "gemini-flash": "Gemini 2.5 Flash",
    }
    EMB_NAMES = {
        "bge-m3": "BGE-M3",
        "openai-ada-002": "OpenAI ada-002",
        "phobert": "PhoBERT (bi-encoder)",
        "multilingual-e5": "multilingual-e5-base",
    }

    def emb_label(self, key: str) -> str:
        base, _, suffix = key.partition("+")
        return self.EMB_NAMES.get(base, base) + (" + header" if suffix else "")

    def next_table_label(self) -> str:
        """Nhãn của bảng sắp được thêm, để tham chiếu trong đoạn văn đứng ngay trước bảng."""
        return f"Bảng {self.num.chapter}.{self.num.tables + 1}"

    def llm_score(self, key: str) -> float:
        return float(self.llm[self.llm["llm"] == key]["selection_score"].iloc[0])

    def champion(self) -> dict:
        row = self.llm[self.llm["champion"] == "x"].iloc[0].to_dict()
        row["display"] = self.LLM_NAMES.get(row["llm"], row["llm"])
        return row

    # ============================================================
    def chapter1(self) -> None:
        kit.new_section(self.doc, "decimal", 1)
        self.h1("1. GIỚI THIỆU")
        self.h2("1.1. Thông tin cơ bản")
        self.p(
            "Dự án được thực hiện trong khuôn khổ học phần Phát triển hệ thống thông minh, "
            "thuộc nhóm đề tài số 6 - RAG-based Document QA Assistant. Thông tin chung của "
            "dự án được tóm tắt trong Bảng 1.1."
        )
        leader = next(m for m in MEMBERS if m.is_leader)
        self.table(
            "Thông tin chung của dự án",
            ["Hạng mục", "Nội dung"],
            [
                ["Học phần", f"{COURSE} ({CLASS_GROUP})"],
                ["Tên đề tài", PROJECT_TITLE],
                ["Giảng viên hướng dẫn", LECTURER],
                ["Nhóm thực hiện", f"{TEAM_NAME}, lớp {CLASS_NAME}"],
                ["Trưởng nhóm", f"{leader.name} - {leader.student_id}"],
                ["Thời gian thực hiện", "Từ 02/11/2026 đến 27/11/2026 (4 tuần, 20 ngày làm việc)"],
                [
                    "Phạm vi dữ liệu",
                    "Quy chế, quy định công khai của Học viện Công nghệ Bưu chính Viễn thông",
                ],
                [
                    "Sản phẩm",
                    "Web chatbot; hệ thống đánh giá RAG tự động; kiến trúc LLMOps; bộ tài liệu",
                ],
                ["Địa chỉ sử dụng", DEMO_URL],
                ["Mã nguồn", REPO_URL],
            ],
            [4.5, 11.5],
        )

        self.h2("1.2. Động lực và Mục tiêu")
        self.h3("1.2.1. Động lực")
        self.p(
            "Sinh viên và cán bộ thường xuyên cần tra cứu quy chế đào tạo, quy định tuyển sinh, "
            "quy định về văn bằng, học liệu... Các văn bản này dài hàng chục trang, nhiều văn "
            "bản chỉ có ở dạng bản scan, nội dung liên quan nằm rải rác ở nhiều Điều, Khoản. "
            "Việc tìm đúng quy định mất thời gian và dễ nhầm giữa các phiên bản (ví dụ quy chế "
            "tuyển sinh năm 2025 và năm 2026)."
        )
        self.p(
            "Mô hình ngôn ngữ lớn có khả năng trả lời bằng ngôn ngữ tự nhiên nhưng không biết "
            "nội dung văn bản nội bộ và có thể bịa thông tin. Kiến trúc RAG giải quyết vấn đề "
            "này bằng cách truy xuất các đoạn văn bản liên quan rồi yêu cầu mô hình chỉ trả lời "
            "dựa trên các đoạn đó, kèm trích dẫn nguồn để người dùng kiểm chứng."
        )
        self.h3("1.2.2. Mục tiêu")
        self.p("Dự án đặt ra các mục tiêu cụ thể sau:", indent=False)
        self.ul(
            [
                "Xây dựng web chatbot trả lời câu hỏi về quy chế, quy định bằng tiếng Việt, "
                "trả lời theo luồng (streaming), có trích dẫn văn bản, trang và Điều làm căn cứ; "
                "từ chối khi tài liệu không có thông tin.",
                "So sánh có định lượng bốn mô hình embedding và bốn mô hình LLM, lựa chọn "
                "phương án tối ưu về chất lượng, độ trễ và chi phí (chuẩn đầu ra CLO1).",
                "Xây dựng kiến trúc hoàn chỉnh với LangChain, ChromaDB/FAISS và Ragas, đóng gói "
                "container, có CI/CD (chuẩn đầu ra CLO2).",
                "Áp dụng LLMOps: prompt registry có phiên bản, đánh giá RAG tự động có quality "
                "gate, giám sát vận hành, triển khai tự động lên tên miền công khai *.pages.dev.",
            ]
        )

        self.h2("1.3. Thành viên và Phân công vai trò")
        self.p(
            "Nhóm gồm bốn thành viên, phân công theo bốn mảng chính của một hệ thống RAG: kiến "
            "trúc và vận hành, dữ liệu và đánh giá, mô hình, ứng dụng và triển khai. Các hạng "
            "mục giao thoa (ví dụ quality gate trong CI) được hai thành viên phụ trách cùng thực "
            "hiện."
        )
        self.table(
            "Thành viên và phân công vai trò",
            ["STT", "Họ và tên", "Mã sinh viên", "Vai trò", "Nhiệm vụ chính"],
            [
                [str(i), m.name, m.student_id, m.role, m.tasks]
                for i, m in enumerate(sorted(MEMBERS, key=lambda m: not m.is_leader), start=1)
            ],
            [1.0, 3.2, 2.6, 3.4, 5.8],
            numeric={0},
        )

        self.h2("1.4. Lịch trình và Các mốc quan trọng")
        self.p(
            "Dự án được thực hiện trong 4 tuần, chia thành các giai đoạn nối tiếp nhau; chi "
            "tiết từng đầu việc được theo dõi trong bảng phân rã công việc (WBS). Bảng 1.3 tóm "
            "tắt các giai đoạn và mốc kiểm soát."
        )
        self.table(
            "Lịch trình và các mốc quan trọng",
            ["Tuần", "Thời gian", "Công việc chính", "Mốc / sản phẩm"],
            [
                [
                    "1",
                    week_range(1),
                    "Phân tích yêu cầu, chọn phạm vi dữ liệu, thu thập văn bản, "
                    "OCR và làm sạch; khung dự án, repository",
                    "M1: Kế hoạch dự án, corpus đã số hóa",
                ],
                [
                    "2",
                    week_range(2),
                    "Pipeline RAG (LangChain, ChromaDB), API FastAPI, giao diện "
                    "chatbot; testset đánh giá",
                    "M2: Bản chạy được end-to-end",
                ],
                [
                    "3",
                    week_range(3),
                    "Thí nghiệm so sánh embedding và LLM, đánh giá Ragas, cải "
                    "tiến prompt và chunking; MLflow, Prometheus, Grafana",
                    "M3: Chốt mô hình, báo cáo thực nghiệm",
                ],
                [
                    "4",
                    week_range(4),
                    "Docker Compose, CI/CD, triển khai Cloudflare Pages, kiểm "
                    "thử; hoàn thiện báo cáo và slide",
                    "M4: Hệ thống công khai, nộp sản phẩm",
                ],
            ],
            [1.2, 2.6, 7.6, 4.6],
            numeric={0, 1},
        )

    # ============================================================
    def chapter2(self) -> None:
        self.h1("2. TRIỂN KHAI DỰ ÁN")
        self.h2("2.1. Thu thập dữ liệu")
        self.h3("2.1.1. Kho tài liệu")
        self.p(
            "Kho tài liệu gồm các văn bản công khai do Học viện ban hành, tải từ các cổng thông "
            "tin của Học viện (phòng Đào tạo, tuyển sinh). Văn bản được chọn theo tiêu chí: là "
            "quy định có hiệu lực, liên quan trực tiếp tới người học, có cấu trúc Chương - Điều "
            "rõ ràng. Danh sách văn bản trình bày ở Bảng 2.1."
        )
        rows = []
        for item in sorted(self.eda["per_document"], key=lambda d: -d["pages"]):
            rows.append(
                [item["source"], str(item["pages"]), fmt_int(item["words"]), str(item["chunks"])]
            )
        self.table(
            "Danh sách văn bản trong kho tài liệu",
            ["Văn bản (tên file rút gọn)", "Số trang", "Số từ", "Số chunk"],
            rows,
            [8.5, 2.2, 2.8, 2.5],
            numeric={1, 2, 3},
        )
        self.p(
            f"Tổng cộng {self.eda['documents']} văn bản, {self.eda['pages']} trang, khoảng "
            f"{fmt_int(self.eda['words'])} từ. Toàn bộ văn bản là bản scan (không có lớp văn "
            "bản), vì vậy bước số hóa bằng OCR là bắt buộc trước khi đưa vào hệ thống."
        )
        self.h3("2.1.2. Số hóa văn bản bằng mô hình thị giác - ngôn ngữ")
        self.p(
            "Các công cụ OCR truyền thống nhận dạng kém với bản scan tiếng Việt có dấu, bảng "
            "biểu và con dấu. Nhóm sử dụng mô hình thị giác - ngôn ngữ Qwen2.5-VL 7B chạy cục bộ "
            "qua Ollama: mỗi trang PDF được kết xuất thành ảnh và mô hình được yêu cầu chép lại "
            "nguyên văn nội dung dưới dạng văn bản có cấu trúc. Kết quả được lưu đệm theo từng "
            "trang để không phải OCR lại."
        )
        self.p(
            "Mô hình sinh đôi khi gặp lỗi đặc trưng: sinh lặp vô hạn một dòng, sinh khung "
            '"Chương/Điều/Khoản" rỗng không có nội dung, hoặc trả về kết quả rỗng. Nhóm xây '
            "dựng bộ kiểm tra chất lượng OCR tự động (độ dài, tỉ lệ dòng lặp, tỉ lệ dòng khung "
            "rỗng, tỉ lệ dòng có nội dung); trang không đạt được OCR lại với tham số khác. Sau "
            "bước này, chỉ 3 trong 278 trang (trang trắng hoặc chỉ có chữ ký) không có nội dung "
            "hữu ích."
        )
        self.h3("2.1.3. Bộ kiểm thử đánh giá")
        self.p(
            "Để đánh giá khách quan, nhóm xây dựng bộ kiểm thử (testset) có đáp án chuẩn. Các "
            "đoạn văn bản được lấy mẫu phân tầng theo văn bản (tỉ lệ theo số chunk, tối thiểu 2 "
            "câu cho mỗi văn bản, hạt giống ngẫu nhiên cố định). Với mỗi đoạn, mô hình GPT-4.1 "
            "mini - không thuộc nhóm mô hình được so sánh nhằm tránh thiên vị - sinh một câu hỏi "
            "thực tế và câu trả lời chuẩn nằm hoàn toàn trong đoạn đó."
        )
        self.p(
            "Nhóm rà soát thủ công toàn bộ câu hỏi, loại các câu hỏi dạng siêu dữ liệu (hỏi số "
            "trang, số Điều), câu hỏi về nội dung đề thi mẫu, câu hỏi trùng ý và câu có dữ liệu "
            "OCR khuyết. Bộ kiểm thử cuối cùng gồm "
            f"{self.testset_in_scope()} câu hỏi trong phạm vi và {self.testset_out_scope()} câu "
            "hỏi ngoài phạm vi (thời tiết, giá vé xe buýt...) dùng để kiểm tra khả năng từ chối."
        )

        self.h2("2.2. Phương pháp huấn luyện")
        self.p(
            "Hệ thống RAG không huấn luyện lại (fine-tune) mô hình. Chất lượng được quyết định "
            "bởi: (1) lựa chọn mô hình embedding và cách chia đoạn văn bản cho bước truy xuất; "
            "(2) lựa chọn LLM và thiết kế prompt cho bước sinh câu trả lời. Vì vậy phương pháp "
            "của nhóm là thực nghiệm có kiểm soát: cố định dữ liệu và bộ kiểm thử, thay đổi "
            "từng thành phần, đo bằng các chỉ số định lượng và ghi lại toàn bộ lần chạy trên "
            "MLflow."
        )
        self.h3("2.2.1. Các mô hình embedding được so sánh")
        self.table(
            "Các mô hình embedding được so sánh",
            ["Mô hình", "Nguồn / cách chạy", "Số chiều", "Đặc điểm"],
            [
                [
                    "text-embedding-ada-002",
                    "OpenAI API",
                    "1536",
                    "Mô hình thương mại, đa ngôn ngữ, tính phí theo token",
                ],
                [
                    "BGE-M3",
                    "Ollama (GPU cục bộ)",
                    "1024",
                    "Đa ngôn ngữ, ngữ cảnh dài 8192 token, mã nguồn mở",
                ],
                [
                    "PhoBERT (vietnamese-bi-encoder)",
                    "HuggingFace (CPU)",
                    "768",
                    "Huấn luyện riêng cho tiếng Việt, cần tách từ (pyvi), tối đa 256 token",
                ],
                [
                    "multilingual-e5-base",
                    "HuggingFace (CPU)",
                    "768",
                    'Đa ngôn ngữ, yêu cầu tiền tố "query:" / "passage:"',
                ],
            ],
            [4.4, 3.4, 1.8, 6.4],
            numeric={2},
        )
        self.p(
            "Chỉ số đánh giá truy xuất: Hit@k (tỉ lệ câu hỏi có đoạn đúng trong k kết quả đầu), "
            "MRR (trung bình nghịch đảo thứ hạng của đoạn đúng đầu tiên), nDCG@5 và độ trễ "
            "truy vấn p50/p95. Một đoạn được coi là đúng nếu trùng với đoạn dùng để sinh câu "
            "hỏi, hoặc cùng văn bản và trùng ít nhất 60% từ với đoạn đó."
        )
        self.h3("2.2.2. Các mô hình ngôn ngữ lớn được so sánh")
        self.table(
            "Các mô hình ngôn ngữ lớn được so sánh",
            ["Mô hình", "Cách chạy", "Đặc điểm"],
            [
                [
                    "Llama 3.1 8B Instruct",
                    "Ollama, GPU cục bộ",
                    "Mô hình mở của Meta, hỗ trợ đa ngôn ngữ",
                ],
                ["Mistral 7B Instruct", "Ollama, GPU cục bộ", "Mô hình mở, gọn nhẹ, tốc độ cao"],
                [
                    "Qwen3 8B",
                    "Ollama, GPU cục bộ",
                    "Mô hình mở của Alibaba, tiếng Việt tốt; tắt chế độ suy luận để giảm độ trễ",
                ],
                [
                    "Gemini 2.5 Flash",
                    "Google Gemini API",
                    "Mô hình thương mại, ngữ cảnh lớn, tính phí theo token",
                ],
            ],
            [4.4, 3.8, 7.8],
        )
        self.p(
            "Các LLM dùng chung retriever tốt nhất, cùng prompt và nhiệt độ 0,1. Câu trả lời "
            "được chấm tự động bằng thư viện Ragas với mô hình giám khảo GPT-4.1 mini:"
        )
        self.ul(
            [
                "**Faithfulness**: tỉ lệ nhận định trong câu trả lời được ngữ cảnh truy xuất "
                "chứng minh - đo mức độ không bịa đặt.",
                "**Answer relevancy**: mức độ câu trả lời đúng trọng tâm câu hỏi.",
                "**Context precision**: các đoạn liên quan có được xếp ở thứ hạng cao.",
                "**Context recall**: ngữ cảnh truy xuất có chứa đủ thông tin của đáp án chuẩn.",
                "**Refusal accuracy**: tỉ lệ từ chối đúng với câu hỏi ngoài phạm vi; kèm "
                "độ trễ p50/p95 của toàn bộ luồng hỏi đáp.",
            ]
        )
        weights = "faithfulness 0,35; answer relevancy 0,25; refusal accuracy 0,20; context recall 0,10; context precision 0,10"
        self.p(
            f"Điểm lựa chọn là tổng có trọng số ({weights}), với ràng buộc độ trễ p95 không quá "
            "20 giây. Trọng số ưu tiên tính trung thực và khả năng từ chối vì với văn bản quy "
            "chế, một câu trả lời sai còn nguy hại hơn việc không trả lời. Do giám khảo Ragas "
            "là một LLM, cùng một cấu hình chấm hai lần có thể chênh khoảng 0,01; vì vậy các mô "
            "hình có điểm chênh nhau dưới 0,01 được coi là ngang nhau và mô hình có độ trễ p95 "
            "thấp hơn được ưu tiên."
        )
        self.h3("2.2.3. Thiết kế prompt")
        self.p(
            "Prompt được quản lý trong prompt registry có phiên bản (tệp YAML và MLflow Prompt "
            f"Registry, alias production/staging). Phiên bản {self.gate['prompt_version']} đang "
            "dùng quy định: chỉ trả lời dựa trên các đoạn ngữ cảnh được đánh số; nếu không có "
            "thông tin thì trả lời đúng một câu từ chối cố định; câu đầu tiên trả lời thẳng vào "
            "câu hỏi rồi mới liệt kê chi tiết; giữ nguyên con số, mốc thời gian; trích dẫn dạng "
            "[1], [1][3] sau mỗi ý. Mỗi thay đổi prompt phải qua đánh giá Ragas trước khi chuyển "
            "alias."
        )

        self.h2("2.3. Quy trình xử lý hệ thống")
        self.p(
            "Hệ thống gồm hai luồng: luồng nạp tài liệu (ingest) chạy khi khởi tạo hoặc khi quản "
            "trị viên tải lên tài liệu mới, và luồng hỏi đáp chạy cho mỗi câu hỏi (Hình 2.1)."
        )
        self.figure("rag_pipeline.png", "Luồng nạp tài liệu và luồng hỏi đáp của DocQA")
        self.h3("2.3.1. Luồng nạp tài liệu")
        self.ul(
            [
                "Đọc tài liệu: PDF (PyMuPDF; trang scan lấy từ kết quả OCR), DOCX, TXT/MD.",
                "Làm sạch: chuẩn hóa Unicode NFC, bỏ số trang, khoảng trắng thừa, ký hiệu định dạng.",
                'Chia đoạn: RecursiveCharacterTextSplitter ưu tiên ranh giới "Chương", "Điều", '
                f"đoạn, câu; kích thước {self.params['rag']['chunk_size']} ký tự, chồng lấn "
                f"{self.params['rag']['chunk_overlap']} ký tự; gắn siêu dữ liệu văn bản, trang, Điều.",
                'Contextual chunk header: thêm dòng "tên văn bản - Điều" vào đầu mỗi chunk.',
                "Sinh vector bằng BGE-M3 và lưu vào ChromaDB (khoảng cách cosine, chỉ mục HNSW); "
                "ID chunk tính theo nội dung nên nạp lại không tạo bản ghi trùng.",
            ]
        )
        self.h3("2.3.2. Luồng hỏi đáp")
        self.ul(
            [
                f"Truy xuất top-{self.params['rag']['top_k']} chunk gần nhất với câu hỏi.",
                "Ghép ngữ cảnh có đánh số kèm nguồn, đưa vào prompt phiên bản production.",
                "LLM sinh câu trả lời, trả về trình duyệt theo luồng (NDJSON): trước tiên là danh "
                "sách nguồn, sau đó từng token, cuối cùng là thời gian xử lý.",
                "Ghi nhận chỉ số Prometheus (độ trễ từng giai đoạn, điểm liên quan, độ dài câu "
                "trả lời) và phản hồi hữu ích / không hữu ích của người dùng.",
            ]
        )

        self.h2("2.4. Sơ đồ hệ thống")
        self.h3("2.4.1. Kiến trúc tổng thể")
        self.p(
            "Hình 2.2 mô tả kiến trúc triển khai. Người dùng truy cập giao diện web tĩnh phân "
            "phối qua mạng CDN của Cloudflare Pages. Các yêu cầu /api/* được Pages Function "
            "chuyển tiếp tới máy chủ ứng dụng của nhóm qua kết nối có xác thực bằng khóa bí mật, "
            "nên dịch vụ phía sau không nhận yêu cầu trực tiếp từ Internet."
        )
        self.figure("architecture.png", "Kiến trúc tổng thể hệ thống DocQA")
        self.table(
            "Các thành phần của hệ thống",
            ["Thành phần", "Công nghệ", "Vai trò"],
            [
                [
                    "Giao diện web",
                    "HTML, CSS, JavaScript; Cloudflare Pages",
                    "Khung chat, hiển thị nguồn, phản hồi, quản lý tài liệu",
                ],
                [
                    "Cổng API công khai",
                    "Cloudflare Pages Functions",
                    "Chuyển tiếp /api/*, gắn khóa xác thực, tắt bộ đệm",
                ],
                [
                    "Dịch vụ API",
                    "FastAPI, Uvicorn",
                    "Hỏi đáp (thường và streaming), tải tài liệu, phản hồi, health/ready, metrics",
                ],
                [
                    "Pipeline RAG",
                    "LangChain 1.5",
                    "Nạp, chia đoạn, truy xuất, ghép prompt, gọi LLM",
                ],
                ["Vector DB", "ChromaDB 1.5 (FAISS để đối chiếu)", "Lưu và tìm kiếm vector"],
                [
                    "Mô hình",
                    "Ollama (BGE-M3, Qwen3...), API OpenAI/Gemini",
                    "Embedding và sinh câu trả lời",
                ],
                ["Theo dõi thí nghiệm", "MLflow 3", "Lưu tham số, chỉ số, prompt registry"],
                ["Giám sát", "Prometheus, Grafana", "Thu thập chỉ số, dashboard, cảnh báo"],
                [
                    "Đóng gói, CI/CD",
                    "Docker Compose, GitHub Actions, GHCR",
                    "Kiểm thử, build image, đánh giá, triển khai",
                ],
            ],
            [3.4, 5.2, 7.4],
        )
        self.h3("2.4.2. Quy trình LLMOps")
        self.p(
            "Hình 2.3 thể hiện vòng đời LLMOps của hệ thống: mọi thay đổi mã nguồn, prompt hoặc "
            "tham số đều đi qua kiểm thử tự động, đánh giá chất lượng RAG và chỉ được đưa vào "
            "vận hành khi đạt ngưỡng; dữ liệu vận hành (chỉ số, phản hồi) quay lại làm đầu vào "
            "cải tiến."
        )
        self.figure("llmops_flow.png", "Quy trình LLMOps của DocQA")
        self.table(
            "Các luồng tự động trong GitHub Actions",
            ["Workflow", "Kích hoạt", "Các bước"],
            [
                [
                    "CI/CD",
                    "Push, pull request vào nhánh main",
                    "Ruff lint, pytest; build và đẩy image Docker lên GHCR; triển khai web lên "
                    "Cloudflare Pages; cập nhật API trên máy chủ ứng dụng và kiểm thử khói",
                ],
                [
                    "RAG evaluation",
                    "Hằng đêm; thủ công; khi đổi prompt, tham số, mã RAG",
                    "Nạp tài liệu nếu cần, chạy Ragas trên testset, so với ngưỡng (quality gate), "
                    "lưu báo cáo làm artifact và ghi MLflow",
                ],
            ],
            [3.0, 4.2, 8.8],
        )
        self.h3("2.4.3. Quy trình triển khai và tên miền")
        self.p(
            f"Nhóm sử dụng tên miền {DEMO_URL} do Cloudflare Pages cấp. Quy trình triển khai "
            "được tự động hóa bằng script deploy gồm các bước:"
        )
        self.ul(
            [
                "prepare: sinh khóa bí mật dùng để xác thực giữa Pages Function và dịch vụ API, "
                "lưu ở tệp cấu hình cục bộ không đưa lên repository.",
                "docker: build và khởi chạy toàn bộ stack (API, MLflow, Prometheus, Grafana) "
                "bằng Docker Compose; API tự nạp tài liệu ở lần khởi động đầu tiên.",
                "pages: sao chép giao diện web, khai báo biến bí mật cho Pages Function, triển "
                "khai bằng Wrangler.",
                "nginx: cài cấu hình reverse proxy, chỉ chấp nhận yêu cầu có khóa hợp lệ, chỉ "
                "mở đường dẫn /api/, tắt bộ đệm để giữ streaming.",
                "check: kiểm tra đầu cuối, bao gồm cả việc gọi trực tiếp không có khóa phải bị từ chối.",
            ]
        )

    # ============================================================
    def chapter3(self) -> None:
        self.h1("3. KẾT QUẢ")
        self.h2("3.1. Tiền xử lý dữ liệu")
        self.p(
            "Tiền xử lý gồm bốn bước, mỗi bước có kiểm thử đơn vị đi kèm (Bảng 3.1). Hai cải "
            "tiến có ảnh hưởng lớn nhất đến chất lượng là gán Điều chính xác cho từng chunk và "
            "contextual chunk header."
        )
        self.table(
            "Các bước tiền xử lý dữ liệu",
            ["Bước", "Xử lý", "Lý do"],
            [
                [
                    "Kiểm soát OCR",
                    "Phát hiện trang rỗng, quá dài, dòng lặp, khung rỗng; OCR lại",
                    "Loại bỏ nội dung do mô hình sinh sai (hallucination) trước khi index",
                ],
                [
                    "Làm sạch",
                    "Chuẩn hóa NFC, bỏ khối mã, số trang, khoảng trắng thừa; bỏ trang dưới 20 ký tự",
                    "Tiếng Việt có hai cách mã hóa dấu; số trang gây nhiễu truy xuất",
                ],
                [
                    "Chia đoạn theo cấu trúc",
                    'Ưu tiên tách tại "Chương", "Điều"; gán Điều đang hiệu lực ở đầu chunk, kế thừa qua trang',
                    "Mỗi chunk mang trọn một quy định; trích dẫn đúng Điều",
                ],
                [
                    "Contextual header",
                    'Thêm "tên văn bản - Điều" vào đầu chunk trước khi sinh vector',
                    "Chunk giữa văn bản không chứa tên văn bản nên dễ nhầm giữa các văn bản tương tự",
                ],
            ],
            [3.2, 6.6, 6.2],
        )
        self.p(
            f"Sau tiền xử lý, kho tài liệu có {fmt_int(self.eda['chunks'])} chunk, độ dài trung "
            f"bình {fmt_int(self.eda['chunk_chars_mean'])} ký tự; "
            f"{pct(self.eda['chunk_with_article_ratio'])} chunk được gán Điều cụ thể (phần còn "
            "lại là trang bìa, phụ lục, biểu mẫu không thuộc Điều nào)."
        )

        self.h2("3.2. Phân tích dữ liệu khám phá (EDA)")
        self.p(
            "Hình 3.1 cho thấy kho tài liệu không đồng đều: quy định xây dựng chương trình đào "
            "tạo và quy chế đào tạo tín chỉ chiếm phần lớn khối lượng, trong khi quy định thi "
            "TOEIC chỉ có một trang. Điều này là lý do testset được lấy mẫu phân tầng với số "
            "câu tối thiểu cho mỗi văn bản."
        )
        self.figure("eda_documents.png", "Số trang và số từ theo văn bản")
        self.p(
            "Phân bố độ dài trang sau OCR (Hình 3.2, trái) tập trung ở khoảng 1.500 - 3.500 ký "
            "tự, một số trang rất ngắn là trang ký, trang trắng. Phân bố độ dài chunk (phải) có "
            "cực đại sát giới hạn chunk_size, cho thấy phần lớn Điều dài hơn một chunk và được "
            "tách tiếp theo đoạn, câu."
        )
        self.figure("eda_lengths.png", "Phân bố độ dài trang và độ dài chunk")
        self.p(
            "Các cụm từ xuất hiện nhiều nhất (Hình 3.3) phản ánh đúng chủ đề quy chế đào tạo: "
            "sinh viên, chương trình đào tạo, học phần, tín chỉ, tuyển sinh. Hình 3.4 trình bày "
            "cơ cấu bộ kiểm thử theo loại câu hỏi và văn bản nguồn."
        )
        self.figure(
            "eda_keywords.png", "Hai mươi cụm từ xuất hiện nhiều nhất trong kho tài liệu", 12.5
        )
        self.figure("eda_testset.png", "Cơ cấu bộ kiểm thử")

        self.h2("3.3. Xây dựng mô hình")
        self.model_section()

        self.h2("3.4. Giao diện người dùng")
        self.ui_section()

        self.h2("3.5. Kiểm thử và cải tiến")
        self.testing_section()

    def model_section(self) -> None:
        emb = self.emb
        base = emb[~emb["embedding"].str.contains(r"\+")].reset_index(drop=True)
        header = emb[emb["embedding"].str.contains(r"\+")].reset_index(drop=True)
        best_base = base.iloc[0]
        best = emb.iloc[0]
        self.h3("3.3.1. So sánh mô hình embedding")
        self.p(
            f"Bảng 3.2 trình bày kết quả truy xuất trên {self.testset_in_scope()} câu hỏi trong "
            "phạm vi, mỗi mô hình được thử ở hai cấu hình: chunk gốc và chunk có contextual "
            "header. Các bảng được sắp xếp theo MRR giảm dần."
        )
        rows = [
            [
                self.emb_label(r["embedding"]),
                str(int(r["dim"])),
                fmt(r["hit@1"]),
                fmt(r["hit@3"]),
                fmt(r["hit@5"]),
                fmt(r["mrr"]),
                fmt(r["ndcg@5"]),
                fmt(r["query_p50_ms"], 0),
                fmt(r["index_s"], 1),
            ]
            for _, r in emb.iterrows()
        ]
        self.table(
            "Kết quả so sánh mô hình embedding",
            [
                "Embedding",
                "Số chiều",
                "Hit@1",
                "Hit@3",
                "Hit@5",
                "MRR",
                "nDCG@5",
                "Truy vấn p50 (ms)",
                "Index (s)",
            ],
            rows,
            [3.8, 1.4, 1.3, 1.3, 1.3, 1.3, 1.4, 2.0, 1.4],
            numeric=set(range(1, 9)),
        )
        ada = base[base["embedding"] == "openai-ada-002"].iloc[0]
        phobert = base[base["embedding"] == "phobert"].iloc[0]
        self.p(
            f"Ở cấu hình gốc, {self.emb_label(best_base['embedding'])} đạt kết quả cao nhất "
            f"(MRR {fmt(best_base['mrr'])}, Hit@5 {fmt(best_base['hit@5'])}), vượt cả mô hình "
            f"thương mại OpenAI ada-002 (MRR {fmt(ada['mrr'])}). PhoBERT dù được huấn luyện "
            f"riêng cho tiếng Việt chỉ đạt MRR {fmt(phobert['mrr'])}: giới hạn 256 token làm "
            "mất phần cuối của các chunk dài, và văn bản OCR có định dạng bảng gây nhiễu cho "
            "bước tách từ."
        )
        bge_base = base[base["embedding"] == "bge-m3"].iloc[0]
        bge_header = header[header["embedding"] == "bge-m3+header"].iloc[0]
        self.p(
            "Contextual chunk header cải thiện tất cả mô hình. Với BGE-M3, MRR tăng từ "
            f"{fmt(bge_base['mrr'])} lên {fmt(bge_header['mrr'])} và Hit@5 từ "
            f"{fmt(bge_base['hit@5'])} lên {fmt(bge_header['hit@5'])}. Nguyên nhân: câu hỏi "
            'thực tế thường nêu loại văn bản ("theo quy chế tuyển sinh năm 2026..."), trong '
            "khi các chunk ở giữa văn bản không chứa tên văn bản; header bổ sung đúng thông tin "
            "này. Hình 3.5 so sánh trực quan hai cấu hình."
        )
        self.figure("cmp_embeddings.png", "So sánh chất lượng truy xuất của các mô hình embedding")
        self.p(
            f"Nhóm chọn **{self.emb_label(best['embedding'])}** cho hệ thống: chất lượng cao "
            "nhất, chạy cục bộ trên GPU nên không phát sinh chi phí và không gửi dữ liệu nội bộ "
            f"ra bên ngoài, độ trễ truy vấn khoảng {fmt(best['query_p50_ms'], 0)} ms so với "
            f"khoảng {fmt(ada['query_p50_ms'], 0)} ms khi gọi API OpenAI."
        )
        self.h3("3.3.2. So sánh ChromaDB và FAISS")
        chroma = self.vdb.iloc[0]
        faiss = self.vdb.iloc[1]
        self.table(
            f"So sánh vector DB với embedding {self.emb_label(best['embedding'])}",
            ["Vector DB", "Tìm kiếm p50 (ms)", "Tìm kiếm p95 (ms)", "Trùng top-5 với ChromaDB"],
            [
                [
                    chroma["vector_db"],
                    fmt(chroma["search_p50_ms"], 2),
                    fmt(chroma["search_p95_ms"], 2),
                    "-",
                ],
                [
                    faiss["vector_db"],
                    fmt(faiss["search_p50_ms"], 2),
                    fmt(faiss["search_p95_ms"], 2),
                    pct(float(faiss["overlap@5"])),
                ],
            ],
            [6.0, 3.2, 3.2, 3.6],
            numeric={1, 2, 3},
        )
        self.p(
            "FAISS (tìm kiếm chính xác, trong bộ nhớ) nhanh hơn ChromaDB khoảng "
            f"{fmt(chroma['search_p50_ms'] / faiss['search_p50_ms'], 1)} lần và cho kết quả "
            f"top-5 trùng {pct(float(faiss['overlap@5']))}. Tuy vậy với quy mô vài nghìn chunk, "
            "cả hai đều dưới 2 ms - không đáng kể so với thời gian sinh câu trả lời (hàng "
            "giây). Nhóm chọn ChromaDB vì lưu trữ bền vững, hỗ trợ lọc theo siêu dữ liệu (xóa "
            "theo văn bản khi tài liệu được cập nhật) và tích hợp sẵn với LangChain."
        )

        self.h3("3.3.3. So sánh mô hình ngôn ngữ lớn")
        llm = self.llm
        champion = self.champion()
        rows = [
            [
                self.LLM_NAMES.get(r["llm"], r["llm"]),
                fmt(r["faithfulness"]),
                fmt(r["answer_relevancy"]),
                fmt(r["context_precision"]),
                fmt(r["context_recall"]),
                fmt(r["refusal_accuracy"]),
                fmt(r["false_refusal_rate"]),
                fmt(r["latency_p50_ms"] / 1000, 1),
                fmt(r["latency_p95_ms"] / 1000, 1),
                fmt(r["selection_score"], 4),
            ]
            for _, r in llm.iterrows()
        ]
        self.table(
            f"Kết quả so sánh LLM (embedding {self.emb_label(best['embedding'])}, Ragas)",
            [
                "LLM",
                "Faith.",
                "Ans. rel.",
                "Ctx. prec.",
                "Ctx. rec.",
                "Từ chối đúng",
                "Từ chối nhầm",
                "p50 (s)",
                "p95 (s)",
                "Điểm",
            ],
            rows,
            [3.0, 1.4, 1.4, 1.4, 1.4, 1.6, 1.6, 1.3, 1.3, 1.6],
            numeric=set(range(1, 10)),
        )
        self.figure("cmp_llms_ragas.png", "So sánh các LLM theo chỉ số Ragas")
        self.figure("cmp_llms_latency.png", "Độ trễ trả lời của các LLM", 12.5)
        for text in self.llm_analysis(champion):
            self.p(text)

        self.h3("3.3.4. Cấu hình được chọn")
        rag = self.params["rag"]
        self.table(
            "Cấu hình RAG được chọn cho hệ thống",
            ["Tham số", "Giá trị"],
            [
                ["Embedding", self.emb_label(best["embedding"])],
                ["LLM", champion["display"]],
                ["Vector DB", "ChromaDB, khoảng cách cosine"],
                [
                    "Kích thước chunk / chồng lấn",
                    f"{rag['chunk_size']} / {rag['chunk_overlap']} ký tự",
                ],
                ["Số đoạn truy xuất (top-k)", str(rag["top_k"])],
                ["Contextual chunk header", "Bật"],
                [
                    "Prompt",
                    f"{rag['prompt_name']}, alias production = {self.gate['prompt_version']}",
                ],
                ["Nhiệt độ sinh", fmt(rag["temperature"], 1)],
            ],
            [6.0, 10.0],
        )

    def llm_analysis(self, champion: dict) -> list[str]:
        """Nhận xét kết quả LLM, sinh từ số liệu của lần chạy (không ghi cứng con số)."""
        rows = {r["llm"]: r for _, r in self.llm.iterrows()}
        name = self.LLM_NAMES.get

        def best(metric: str, highest: bool = True) -> dict:
            pick = max if highest else min
            return pick(rows.values(), key=lambda r: r[metric])

        faithful = best("faithfulness")
        relevant = best("answer_relevancy")
        fastest = best("latency_p50_ms", highest=False)
        texts = [
            f"Về độ trung thực, {name(faithful['llm'])} dẫn đầu với faithfulness "
            f"{fmt(faithful['faithfulness'])}: hầu hết nhận định trong câu trả lời đều suy ra "
            "được từ ngữ cảnh truy xuất. Đây là tiêu chí quan trọng nhất với bài toán tra cứu "
            "quy chế, vì một câu trả lời sai về điều kiện, mốc thời gian có thể gây hậu quả "
            "cho người học."
        ]
        if relevant["llm"] != faithful["llm"]:
            texts.append(
                f"{name(relevant['llm'])} có answer relevancy cao nhất "
                f"({fmt(relevant['answer_relevancy'])}) nhờ câu trả lời dài, diễn giải đầy đủ "
                f"(trung bình {fmt_int(relevant['answer_chars_avg'])} ký tự), nhưng đổi lại "
                f"faithfulness chỉ đạt {fmt(relevant['faithfulness'])} và tỉ lệ từ chối đúng "
                f"câu hỏi ngoài phạm vi là {pct(float(relevant['refusal_accuracy']))}: mô hình "
                "có xu hướng bổ sung kiến thức ngoài tài liệu."
            )
        over_refusers = [
            r
            for r in rows.values()
            if r["false_refusal_rate"] >= 2 * champion["false_refusal_rate"]
        ]
        for r in over_refusers:
            texts.append(
                f"{name(r['llm'])} từ chối đúng các câu ngoài phạm vi nhưng lại từ chối nhầm "
                f"{pct(float(r['false_refusal_rate']))} câu trong phạm vi, tức là bỏ sót thông "
                "tin có trong ngữ cảnh - mô hình áp dụng quy tắc từ chối của prompt quá chặt."
            )
        too_slow = [r for r in rows.values() if r["latency_p95_ms"] > P95_LIMIT_MS]
        if too_slow:
            latency_note = "; ".join(
                f"{name(r['llm'])} có p95 {fmt(r['latency_p95_ms'] / 1000, 1)} giây"
                for r in too_slow
            ) + (
                f", vượt ràng buộc {P95_LIMIT_MS // 1000} giây nên bị loại khỏi lựa chọn dù "
                "điểm chất lượng thế nào"
            )
        else:
            latency_note = (
                f"Mọi mô hình đều đáp ứng ràng buộc p95 không quá {P95_LIMIT_MS // 1000} giây"
            )
        texts.append(
            f"Về tốc độ, {name(fastest['llm'])} có độ trễ trung vị thấp nhất "
            f"({fmt(fastest['latency_p50_ms'] / 1000, 1)} giây). {latency_note}. Mô hình qua API "
            "phụ thuộc thêm vào mạng và giới hạn tần suất gọi của nhà cung cấp."
        )
        top = max(rows.values(), key=lambda r: r["selection_score"])
        if top["llm"] != champion["llm"]:
            texts.append(
                f"{name(top['llm'])} có điểm lựa chọn cao nhất ({fmt(top['selection_score'], 4)}) "
                f"nhưng chỉ hơn {champion['display']} "
                f"{fmt(top['selection_score'] - champion['selection_score'], 4)} điểm, nhỏ hơn "
                "sai số giữa hai lần chấm nên hai mô hình được coi là ngang nhau. Khi đó "
                f"{champion['display']} được chọn vì độ trễ p95 chỉ "
                f"{fmt(champion['latency_p95_ms'] / 1000, 1)} giây so với "
                f"{fmt(top['latency_p95_ms'] / 1000, 1)} giây, faithfulness cao hơn "
                f"({fmt(champion['faithfulness'])} so với {fmt(top['faithfulness'])}) và tỉ lệ "
                f"từ chối nhầm thấp hơn ({pct(float(champion['false_refusal_rate']))} so với "
                f"{pct(float(top['false_refusal_rate']))})."
            )
        texts.append(
            "Tổng hợp theo điểm lựa chọn có trọng số và quy tắc hòa điểm đã nêu ở mục 2.2, "
            f"{champion['display']} ({fmt(champion['selection_score'])} điểm) được chọn làm "
            "mô hình production. Ngoài chất lượng, mô hình chạy cục bộ nên không "
            "phát sinh chi phí theo lượt gọi và dữ liệu câu hỏi không rời khỏi hạ tầng của nhóm."
        )
        return texts

    def ui_section(self) -> None:
        self.p(
            "Giao diện web được thiết kế tối giản, tập trung vào hội thoại. Các chức năng chính:"
        )
        self.ul(
            [
                "Khung chat hiển thị câu trả lời theo luồng, định dạng gạch đầu dòng và số trích dẫn.",
                'Mục "Nguồn tham khảo" dưới mỗi câu trả lời: tên văn bản, trang, Điều, điểm liên '
                "quan và trích đoạn - người dùng kiểm chứng được từng nhận định.",
                "Nút đánh giá hữu ích / không hữu ích, dữ liệu được lưu để theo dõi chất lượng.",
                "Danh sách tài liệu đã nạp và chức năng tải lên, xóa tài liệu dành cho quản trị "
                "viên (xác thực bằng mã quản trị).",
                "Đèn trạng thái kết nối tới API; giao diện co giãn trên điện thoại.",
            ]
        )
        shots = [
            ("chat_answer.png", "Giao diện hỏi đáp với câu trả lời có trích dẫn", 15.5),
            ("chat_sources.png", "Nguồn tham khảo kèm theo câu trả lời", 15.5),
            ("chat_refusal.png", "Từ chối trả lời câu hỏi ngoài phạm vi tài liệu", 15.5),
            ("documents_admin.png", "Danh sách tài liệu và chức năng quản trị", 15.5),
            ("mobile.png", "Giao diện trên điện thoại", 6.5),
            ("grafana.png", "Dashboard giám sát Grafana", 15.5),
            ("mlflow.png", "Theo dõi thí nghiệm trên MLflow", 15.5),
        ]
        for name, caption, width in shots:
            self.figure(name, caption, width, folder=SCREENSHOTS_DIR)

    def testing_section(self) -> None:
        self.h3("3.5.1. Kiểm thử tự động")
        self.p(
            "Mã nguồn có bộ kiểm thử đơn vị và tích hợp (pytest) chạy trên mỗi lần push, sử "
            "dụng embedding và LLM giả lập để không phụ thuộc GPU hay API trả phí:"
        )
        self.table(
            "Các nhóm kiểm thử tự động",
            ["Nhóm kiểm thử", "Nội dung kiểm tra"],
            [
                [
                    "Xử lý văn bản",
                    "Chuẩn hóa NFC, bỏ số trang; gán Điều (kể cả heading dạng markdown, chunk bắt đầu giữa Điều); ID ổn định; contextual header",
                ],
                [
                    "Kiểm soát OCR",
                    "Nhận diện đúng trang hợp lệ và 5 dạng lỗi: rỗng, dòng lặp, khung rỗng, bảng khung, quá dài",
                ],
                [
                    "Nạp tài liệu, prompt",
                    "Đọc PDF/DOCX/TXT, từ chối định dạng lạ; nạp prompt theo alias và phiên bản",
                ],
                [
                    "API",
                    "Health/ready, hỏi đáp thường và streaming, phản hồi, tải lên (giới hạn dung lượng, tên tệp an toàn, mã quản trị), xóa tài liệu",
                ],
            ],
            [4.0, 12.0],
        )
        self.h3("3.5.2. Đánh giá RAG tự động và quality gate")
        summary = self.gate["summary"]
        thresholds = self.gate["thresholds"]
        rows = [
            [
                name,
                fmt(summary[name]),
                fmt(minimum, 2),
                "Đạt" if summary[name] >= minimum else "Không đạt",
            ]
            for name, minimum in thresholds.items()
        ]
        self.p(
            "Workflow RAG evaluation chạy Ragas trên toàn bộ testset với cấu hình production và "
            "so sánh với ngưỡng trong params.yaml; workflow báo lỗi nếu bất kỳ chỉ số nào dưới "
            f"ngưỡng. Kết quả lần chạy gần nhất ({self.gate['llm']}, prompt "
            f"{self.gate['prompt_version']}, {self.gate['samples']} câu):"
        )
        self.table(
            "Kết quả quality gate của cấu hình production",
            ["Chỉ số", "Kết quả", "Ngưỡng", "Đánh giá"],
            rows,
            [5.0, 3.0, 3.0, 5.0],
            numeric={1, 2, 3},
        )
        self.h3("3.5.3. Các vòng cải tiến")
        self.p(
            "Trong quá trình phát triển, mỗi lỗi quan sát được đều được phân tích nguyên nhân, "
            f"sửa và đo lại. {self.next_table_label()} tổng hợp các cải tiến chính."
        )
        self.table(
            "Các cải tiến chính trong quá trình phát triển",
            ["Vấn đề quan sát", "Nguyên nhân", "Cải tiến", "Kết quả"],
            [
                [
                    "Toàn bộ PDF không trích được chữ",
                    "Văn bản là bản scan",
                    "OCR bằng Qwen2.5-VL",
                    "275/278 trang có nội dung",
                ],
                [
                    "OCR sinh lặp vô hạn, khung Điều rỗng",
                    "Lỗi sinh của mô hình VLM",
                    "Bộ kiểm tra chất lượng + OCR lại",
                    "Khôi phục 26/29 trang lỗi",
                ],
                [
                    "Trích dẫn sai Điều",
                    "Chunk giữa Điều nhận heading của Điều sau",
                    "Gán Điều hiệu lực tại đầu chunk",
                    "Trích dẫn đúng Điều trong các ví dụ kiểm tra",
                ],
                [
                    "Trích dẫn dạng [n3], câu từ chối kèm nguồn",
                    "Prompt v2 chưa quy định rõ",
                    "Prompt v3",
                    "Định dạng trích dẫn ổn định",
                ],
                [
                    "Quality gate không đạt: answer relevancy 0,696 < 0,70",
                    "Câu trả lời chỉ liệt kê, không nêu lại chủ thể câu hỏi",
                    "Prompt v4: câu mở đầu trả lời thẳng câu hỏi (thử trên staging)",
                    "Answer relevancy lên 0,768, đạt gate",
                ],
                [
                    "Llama 3.1 chép câu ví dụ của prompt (53/80 câu), có câu lặp vô hạn",
                    "Prompt v4 chứa câu ví dụ mang nội dung quy chế; không giới hạn độ dài sinh",
                    "Prompt v5 dùng mẫu trung tính; giới hạn 1.024 token đầu ra",
                    f"Selection score Llama 3.1 từ 0,64 lên {fmt(self.llm_score('llama3.1-8b'))}; "
                    f"v5 đạt gate, chuyển production",
                ],
                [
                    "Chunk đầu trang mang nhãn Điều của trang trước",
                    "Tiêu đề Chương in hoa đứng trước heading Điều",
                    "Bỏ qua dòng tiêu đề Chương, Mục, dòng in hoa khi xác định Điều",
                    "27/731 chunk được gán lại đúng Điều",
                ],
                [
                    "Câu từ chối vẫn hiển thị danh sách nguồn",
                    "Nguồn được gửi trước khi biết câu trả lời",
                    "API trả nguồn rỗng; luồng stream gắn cờ từ chối để giao diện ẩn nguồn",
                    "Câu từ chối không kèm nguồn",
                ],
                [
                    "Quality gate báo đạt khi giám khảo hết hạn mức",
                    "Chỉ số NaN so sánh với ngưỡng luôn cho kết quả sai",
                    "Coi NaN là không đạt, dừng đánh giá khi không chấm được câu nào",
                    "Gate phản ánh đúng trạng thái",
                ],
                [
                    "Truy xuất nhầm trang bìa, nhầm văn bản",
                    "Chunk không chứa tên văn bản",
                    "Contextual chunk header, top-k = 5",
                    f"MRR {fmt(self.emb[self.emb['embedding'] == 'bge-m3']['mrr'].iloc[0])} lên {fmt(self.emb.iloc[0]['mrr'])}",
                ],
            ],
            [4.0, 3.8, 4.0, 4.2],
        )
        self.h3("3.5.4. Kiểm tra triển khai")
        self.p(
            f"Sau mỗi lần triển khai, bước kiểm tra đầu cuối xác nhận: trang {DEMO_URL} phản hồi; "
            "đường dẫn /api/ready báo sẵn sàng với số chunk đã nạp; yêu cầu gửi trực tiếp tới "
            "dịch vụ phía sau mà không có khóa xác thực bị từ chối (mã 403). Dashboard Grafana "
            "ghi nhận số câu hỏi, tỉ lệ lỗi và độ trễ theo thời gian thực; các luật cảnh báo "
            "được cấu hình cho độ trễ p95 vượt 20 giây, tỉ lệ lỗi trên 10%, điểm liên quan "
            "thấp, phản hồi tiêu cực tăng đột biến và API ngừng hoạt động."
        )

    # ============================================================
    def chapter4(self) -> None:
        champion = self.champion()
        self.h1("4. TÁC ĐỘNG DỰ KIẾN")
        self.h2("4.1. Thành tựu và lợi ích")
        self.ul(
            [
                f"Hoàn thành web chatbot công khai tại {DEMO_URL}, trả lời câu hỏi quy chế bằng "
                "tiếng Việt kèm trích dẫn văn bản, trang, Điều và biết từ chối khi không có thông tin.",
                "Xây dựng quy trình số hóa văn bản scan tiếng Việt bằng mô hình thị giác - ngôn "
                "ngữ có kiểm soát chất lượng, tái sử dụng được cho các kho văn bản khác.",
                "Thực nghiệm định lượng bốn embedding và bốn LLM trên testset có đáp án chuẩn; "
                f"cấu hình được chọn ({self.emb_label(self.emb.iloc[0]['embedding'])}, "
                f"{champion['display']}) có căn cứ số liệu rõ ràng.",
                "Hệ thống LLMOps đầy đủ: CI/CD, prompt registry, đánh giá Ragas tự động có "
                "quality gate, giám sát và cảnh báo; mọi thí nghiệm được ghi trên MLflow.",
                "Với người dùng: giảm thời gian tra cứu từ hàng chục phút đọc văn bản xuống vài "
                "giây, giảm nhầm lẫn giữa các phiên bản quy định; với nhà trường: giảm tải giải "
                "đáp lặp lại cho phòng Đào tạo.",
            ]
        )
        self.h2("4.2. Hướng cải tiến")
        self.ul(
            [
                "Truy xuất lai (hybrid search) kết hợp BM25 với vector và mô hình xếp hạng lại "
                "(reranker) để tăng độ chính xác ở vị trí đầu.",
                "Nhận diện và ưu tiên văn bản còn hiệu lực khi có nhiều phiên bản; hỏi lại người "
                "dùng khi câu hỏi mơ hồ về năm áp dụng.",
                "Hội thoại nhiều lượt có ghi nhớ ngữ cảnh; viết lại câu hỏi trước khi truy xuất.",
                "Mở rộng testset bằng câu hỏi thực tế thu thập từ phản hồi người dùng; dùng phản "
                "hồi tiêu cực làm dữ liệu cải tiến prompt.",
                "Xác thực người dùng, phân quyền theo đơn vị, nhật ký truy cập; triển khai nhiều "
                "bản sao API với vector DB dạng máy chủ khi lượng người dùng tăng.",
            ]
        )

    def chapter5(self) -> None:
        champion = self.champion()
        self.h1("5. KẾT LUẬN")
        self.p(
            "Dự án đã xây dựng thành công DocQA - hệ thống trợ lý trả lời câu hỏi dựa trên tài "
            "liệu nội bộ theo kiến trúc RAG, đáp ứng các yêu cầu của đề tài. Về chuẩn đầu ra "
            "CLO1, nhóm đã so sánh có định lượng bốn mô hình embedding và bốn mô hình ngôn ngữ "
            f"lớn, lựa chọn {self.emb_label(self.emb.iloc[0]['embedding'])} và "
            f"{champion['display']} dựa trên chất lượng, độ trễ và chi phí. Về chuẩn đầu ra CLO2, "
            "hệ thống có kiến trúc hoàn chỉnh với LangChain, ChromaDB, Ragas, được đóng gói "
            "container và vận hành theo quy trình CI/CD."
        )
        self.p(
            "Bài học rút ra: chất lượng dữ liệu đầu vào (OCR, chia đoạn, siêu dữ liệu) ảnh "
            "hưởng tới kết quả nhiều hơn việc đổi mô hình; một bộ kiểm thử cố định cùng đánh "
            "giá tự động giúp mọi thay đổi được đo lường thay vì cảm tính; mô hình mở chạy cục "
            "bộ đủ đáp ứng bài toán tra cứu văn bản tiếng Việt mà vẫn giữ dữ liệu trong nội bộ."
        )
        self.h2("5.1. Ảnh nhóm")
        frame = self.doc.add_table(rows=1, cols=1)
        frame.style = "Table Grid"
        kit._cell_text(frame.rows[0].cells[0], "\n\n\n(Ảnh nhóm)\n\n\n", align=1)
        self.doc.add_paragraph()
        self.h2("5.2. Nhận xét của các thành viên")
        self.table(
            "Tự đánh giá của các thành viên",
            ["Họ và tên", "Nhận xét và đánh giá"],
            [
                [m.name, self.member_review(m)]
                for m in sorted(MEMBERS, key=lambda m: not m.is_leader)
            ],
            [4.0, 12.0],
        )

    @staticmethod
    def member_review(member) -> str:
        reviews = {
            "Cung Duy Thanh": "Hoàn thành thiết kế kiến trúc và hạ tầng LLMOps (MLflow, prompt registry, "
            "giám sát). Học được cách tổ chức thí nghiệm có kiểm soát và quản lý phiên bản prompt "
            "như mã nguồn. Cần cải thiện việc ước lượng thời gian cho các bước phụ thuộc dữ liệu.",
            "Nguyễn Phú Sang": "Hoàn thành thu thập, số hóa và làm sạch kho tài liệu, xây dựng testset. "
            "Rút ra rằng chất lượng OCR và cách chia đoạn quyết định phần lớn chất lượng truy xuất. "
            "Cần mở rộng testset bằng câu hỏi thực tế từ người dùng.",
            "Ngô Gia Phú": "Hoàn thành tích hợp và so sánh các mô hình embedding, LLM, thiết lập đánh "
            "giá Ragas và quality gate. Hiểu rõ ưu nhược điểm của mô hình mở và mô hình thương mại "
            "với tiếng Việt. Cần tìm hiểu thêm kỹ thuật xếp hạng lại.",
            "Đàm Công Trung": "Hoàn thành API, giao diện chatbot, đóng gói Docker, CI/CD và triển khai "
            "công khai. Nắm được quy trình triển khai an toàn qua lớp chuyển tiếp có xác thực. Cần "
            "bổ sung kiểm thử giao diện tự động.",
        }
        return reviews[member.name]

    def chapter6(self) -> None:
        self.h1("6. NHẬN XÉT CỦA GIÁO VIÊN")
        self.table(
            "Đánh giá của giảng viên",
            ["Tiêu chí", "Điểm", "Nhận xét"],
            [
                ["Ý tưởng (Idea)", "__/10", ""],
                ["Ứng dụng (Application)", "__/30", ""],
                ["Kết quả (Result)", "__/30", ""],
                ["Quản lý dự án (Project management)", "__/10", ""],
                ["Trình bày và báo cáo (Presentation & Report)", "__/20", ""],
                ["Tổng điểm (Total)", "__/100", ""],
            ],
            [6.0, 2.4, 7.6],
            numeric={1},
        )

    def references(self) -> None:
        kit.heading(self.doc, "TÀI LIỆU THAM KHẢO", 1)
        self.headings.append((1, "TÀI LIỆU THAM KHẢO"))
        refs = [
            "Lewis, P. et al. (2020), Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks, NeurIPS 2020.",
            "Es, S., James, J., Espinosa-Anke, L., Schockaert, S. (2024), RAGAs: Automated Evaluation of Retrieval Augmented Generation, EACL 2024 (System Demonstrations).",
            "Chen, J. et al. (2024), BGE M3-Embedding: Multi-Lingual, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation, arXiv:2402.03216.",
            "Nguyen, D. Q., Nguyen, A. T. (2020), PhoBERT: Pre-trained language models for Vietnamese, Findings of EMNLP 2020.",
            "Wang, L. et al. (2024), Multilingual E5 Text Embeddings: A Technical Report, arXiv:2402.05672.",
            "Johnson, J., Douze, M., Jégou, H. (2019), Billion-scale similarity search with GPUs, IEEE Transactions on Big Data.",
            "Malkov, Y. A., Yashunin, D. A. (2018), Efficient and robust approximate nearest neighbor search using Hierarchical Navigable Small World graphs, IEEE TPAMI.",
            "Anthropic (2024), Introducing Contextual Retrieval, anthropic.com/news/contextual-retrieval.",
            "Tài liệu LangChain, ChromaDB, Ragas, MLflow, FastAPI, Prometheus, Grafana, Cloudflare Pages (bản truy cập tháng 11/2026).",
            "Học viện Công nghệ Bưu chính Viễn thông, các văn bản quy chế, quy định công khai liệt kê tại Bảng 2.1.",
        ]
        for index, ref in enumerate(refs, start=1):
            para = kit.paragraph(self.doc, f"[{index}] {ref}", indent=False)
            para.paragraph_format.left_indent = kit.Cm(0.9)
            para.paragraph_format.first_line_indent = kit.Cm(-0.9)

    def appendix(self) -> None:
        kit.heading(self.doc, "PHỤ LỤC", 1)
        self.headings.append((1, "PHỤ LỤC"))
        self.num.chapter = "PL"
        self.num.tables = 0
        self.h2("PL.1. Mã nguồn, slide và tài liệu")
        self.table(
            "Địa chỉ sản phẩm của dự án",
            ["Sản phẩm", "Địa chỉ"],
            [
                ["Hệ thống DocQA (web chatbot)", DEMO_URL],
                ["Repository", REPO_URL],
                ["Mã nguồn (thư mục source)", SOURCE_URL],
                ["Báo cáo, kế hoạch, WBS, slide (thư mục BaoCao)", DOCS_URL],
                [
                    "Slide trình bày",
                    f"BaoCao/{SLIDES_FILE} và BaoCao/{SLIDES_FILE.replace('.pptx', '.pdf')}",
                ],
                ["Hướng dẫn cài đặt, chạy, triển khai", "README.md tại thư mục gốc repository"],
            ],
            [6.0, 10.0],
        )
        self.h2("PL.2. Cấu trúc mã nguồn")
        self.table(
            "Cấu trúc thư mục mã nguồn",
            ["Thư mục", "Nội dung"],
            [
                [
                    "source/app",
                    "Mã ứng dụng: api (FastAPI), rag (nạp, chia đoạn, mô hình, prompt, pipeline), monitoring",
                ],
                ["source/web", "Giao diện web chatbot"],
                [
                    "source/configs",
                    "params.yaml (tham số RAG, đánh giá), prompts (prompt registry), document_titles.yaml",
                ],
                ["source/data", "raw (văn bản gốc), processed (kết quả OCR), eval (testset)"],
                [
                    "source/scripts",
                    "OCR, nạp tài liệu, sinh testset, thí nghiệm, Ragas, đăng ký prompt, vẽ hình, dựng tài liệu",
                ],
                ["source/tests", "Kiểm thử pytest"],
                ["source/docker, docker-compose.yml", "Đóng gói container"],
                ["source/monitoring", "Cấu hình Prometheus, luật cảnh báo, dashboard Grafana"],
                ["source/deploy", "Pages Function, mẫu cấu hình reverse proxy, script triển khai"],
                [".github/workflows", "CI/CD và đánh giá RAG tự động"],
            ],
            [5.0, 11.0],
        )
        self.h2("PL.3. Giao diện lập trình (API)")
        self.table(
            "Các endpoint của dịch vụ API",
            ["Phương thức", "Đường dẫn", "Chức năng"],
            [
                ["GET", "/api/health", "Kiểm tra dịch vụ hoạt động"],
                [
                    "GET",
                    "/api/ready",
                    "Kiểm tra sẵn sàng (đã có dữ liệu), số chunk, mô hình đang dùng",
                ],
                ["POST", "/api/chat", "Hỏi đáp, trả về câu trả lời, nguồn, thời gian xử lý"],
                ["POST", "/api/chat/stream", "Hỏi đáp dạng luồng NDJSON (sources, token, done)"],
                ["POST", "/api/feedback", "Ghi nhận đánh giá hữu ích / không hữu ích"],
                ["GET", "/api/documents", "Danh sách tài liệu đã nạp"],
                ["POST", "/api/documents", "Tải lên và nạp tài liệu (cần mã quản trị)"],
                ["DELETE", "/api/documents/{tên tệp}", "Xóa tài liệu khỏi kho (cần mã quản trị)"],
                ["GET", "/metrics", "Chỉ số Prometheus (chỉ dùng nội bộ)"],
            ],
            [2.6, 5.0, 8.4],
        )

    # ============================================================
    def build(self) -> docx.document.Document:
        self.front_matter()
        self.chapter1()
        self.chapter2()
        self.chapter3()
        self.chapter4()
        self.chapter5()
        self.chapter6()
        self.references()
        self.appendix()
        return self.doc

    # Danh sách đề mục/hình/bảng cho mục lục: lấy từ một lượt dựng nháp
    planned_headings: list[tuple[int, str]] = []
    planned_figures: list[str] = []
    planned_tables: list[str] = []


# ============================================================
# Tính số trang từ PDF
# ============================================================
_SPACE = re.compile(r"\s+")
PAGE_NUMBER_SLACK = 6  # số ký tự tối đa của số trang footer đứng trước nội dung


def _squash(text: str) -> str:
    return _SPACE.sub("", text)


def locate_pages(pdf_path: Path, groups: list[list[str]], body_marker: str) -> dict[str, str]:
    """Tìm trang (đánh số thân bài, bắt đầu từ 1) của từng mục.

    Mỗi nhóm (đề mục, hình, bảng) xếp theo thứ tự xuất hiện nên dò tuần tự trong nhóm,
    sang nhóm mới thì dò lại từ đầu thân bài.
    """
    document = pymupdf.open(pdf_path)
    pages = [_squash(page.get_text()) for page in document]
    marker = _squash(body_marker)
    body_start = next(
        index
        for index, text in enumerate(pages)
        # Số trang ở footer có thể đứng trước nội dung trong text trích xuất (vd "1" + "1. GIỚI
        # THIỆU" -> "11.GIỚI...") nên chỉ yêu cầu marker nằm ngay sau vài ký tự đầu trang
        if marker in text[: len(marker) + PAGE_NUMBER_SLACK] and "MỤCLỤC" not in text
    )
    result: dict[str, str] = {}
    for items in groups:
        cursor = body_start
        for item in items:
            key = _squash(item)
            for index in range(cursor, len(pages)):
                if key in pages[index]:
                    result[item] = str(index - body_start + 1)
                    cursor = index
                    break
    missing = [item for items in groups for item in items if item not in result]
    if missing:
        raise RuntimeError(f"Không định vị được trang cho: {missing[:5]}")
    return result


def render(toc_pages: dict[str, str] | None, plan: Report | None) -> Report:
    report = Report(toc_pages)
    if plan is not None:
        Report.planned_headings = plan.headings
        Report.planned_figures = plan.num.figure_captions
        Report.planned_tables = plan.num.table_captions
    report.build()
    return report


def main() -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    # Lượt 0: thu thập danh sách đề mục/hình/bảng
    draft = render(None, None)
    # Lượt 1: mục lục có đủ dòng (số trang tạm) -> số trang thân bài đã ổn định
    first = render(None, draft)
    first.doc.save(OUTPUT)
    pdf = to_pdf(OUTPUT)
    groups = [
        [text for _, text in draft.headings],
        draft.num.figure_captions,
        draft.num.table_captions,
    ]
    items = [item for group in groups for item in group]
    pages = locate_pages(pdf, groups, "1. GIỚI THIỆU")
    # Lượt 2: điền số trang thật
    final = render(pages, draft)
    final.doc.save(OUTPUT)
    to_pdf(OUTPUT)
    print(f"Đã dựng {OUTPUT} và PDF ({len(items)} mục trong mục lục/danh mục)")


if __name__ == "__main__":
    main()
