"""Nạp số liệu thực nghiệm (reports/) và thông tin dự án dùng chung cho báo cáo, slide."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import yaml

SOURCE_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = SOURCE_DIR.parent
REPORTS_DIR = SOURCE_DIR / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"
SCREENSHOTS_DIR = REPORTS_DIR / "screenshots"
DOCS_DIR = REPO_DIR / "BaoCao"
# Mẫu do môn học cung cấp (bìa, Action Plan, WBS): để trong repo để máy khác build được
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

PROJECT_TITLE = "HỆ THỐNG TRỢ LÝ TỰ ĐỘNG TRẢ LỜI CÂU HỎI DỰA TRÊN TÀI LIỆU NỘI BỘ (DOCQA)"
PROJECT_TITLE_LINES = (
    "HỆ THỐNG TRỢ LÝ TỰ ĐỘNG TRẢ LỜI CÂU HỎI",
    "DỰA TRÊN TÀI LIỆU NỘI BỘ (DOCQA)",
)
PROJECT_SHORT = "DocQA"
COURSE = "Phát triển hệ thống thông minh"
COURSE_CODE = "INT14151"
CLASS_GROUP = "INT14151 - Nhóm 10"
TEAM_NAME = "NHÓM 10 – DOCQA"
LECTURER = "TS. Hà Thị Thanh"
CLASS_NAME = "D24TXCN02-K"
PLACE_DATE = "Hà Nội, tháng 11/2026"
DEMO_URL = "https://docqa-nhom10.pages.dev"
REPO_URL = "https://github.com/ptit-cntt/int14151-nhom10"
SOURCE_URL = f"{REPO_URL}/tree/main/source"
DOCS_URL = f"{REPO_URL}/tree/main/BaoCao"
SLIDES_FILE = "DocQA_Slides.pptx"


@dataclass(frozen=True)
class Member:
    name: str
    student_id: str
    role: str
    tasks: str
    is_leader: bool = False


MEMBERS = [
    Member(
        "Cung Duy Thanh",
        "K24DTCN089",
        "Trưởng nhóm, kiến trúc và LLMOps",
        "Thiết kế kiến trúc, prompt registry, MLflow, giám sát Prometheus/Grafana, "
        "điều phối và tổng hợp báo cáo",
        is_leader=True,
    ),
    Member(
        "Nguyễn Phú Sang",
        "K24DTCN084",
        "Dữ liệu và đánh giá",
        "Thu thập văn bản, OCR và làm sạch, chia chunk, EDA, xây dựng và rà soát testset",
    ),
    Member(
        "Ngô Gia Phú",
        "K24DTCN093",
        "Mô hình và thực nghiệm",
        "Tích hợp embedding/LLM, thí nghiệm so sánh mô hình, đánh giá Ragas, quality gate",
    ),
    Member(
        "Đàm Công Trung",
        "K24DTCN094",
        "Ứng dụng và triển khai",
        "API FastAPI, giao diện web chatbot, Docker, CI/CD GitHub Actions, triển khai "
        "Cloudflare Pages",
    ),
]


def load_params() -> dict:
    with open(SOURCE_DIR / "configs" / "params.yaml", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def load_csv(name: str) -> pd.DataFrame:
    path = REPORTS_DIR / f"{name}.csv"
    if not path.exists():
        raise FileNotFoundError(f"Thiếu {path} - chạy thí nghiệm trước khi dựng tài liệu")
    return pd.read_csv(path)


def load_json(relative: str) -> dict:
    path = REPORTS_DIR / relative
    if not path.exists():
        raise FileNotFoundError(f"Thiếu {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def fmt(value: float, digits: int = 3) -> str:
    """Số thập phân kiểu Việt Nam: dấu phẩy ngăn cách phần thập phân."""
    return f"{value:.{digits}f}".replace(".", ",")


def fmt_int(value: float) -> str:
    """Số nguyên kiểu Việt Nam: dấu chấm ngăn cách hàng nghìn."""
    return f"{int(round(value)):,}".replace(",", ".")


def pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}".replace(".", ",") + "%"


# ---------------- Lịch trình (dùng chung cho Báo cáo, Action Plan, WBS) ----------------
# 20 ngày làm việc (D1-D20), 4 tuần, từ thứ Hai 02/11/2026 đến thứ Sáu 27/11/2026
PROJECT_START = "2026-11-02"
WORKING_DAYS = 20


@dataclass(frozen=True)
class Task:
    wbs: str  # mã WBS, số cấp = số phần
    name: str
    start_day: int  # D1..D20
    end_day: int
    owner: str
    deliverable: str
    status: str = "Done"

    @property
    def level(self) -> int:
        return self.wbs.count(".")


TASKS = [
    Task("1", "Khởi động và lập kế hoạch", 1, 3, "Cung Duy Thanh", "Kế hoạch dự án"),
    Task(
        "1.1",
        "Phân tích yêu cầu đề tài, xác định phạm vi dữ liệu",
        1,
        1,
        "Cả nhóm",
        "Bản phân tích yêu cầu",
    ),
    Task(
        "1.2",
        "Lập kế hoạch dự án và bảng phân rã công việc",
        2,
        2,
        "Cung Duy Thanh",
        "Action Plan, WBS",
    ),
    Task(
        "1.3",
        "Khởi tạo repository, cấu trúc mã nguồn, quy ước làm việc",
        2,
        3,
        "Đàm Công Trung",
        "Repository GitHub",
    ),
    Task("2", "Dữ liệu", 2, 10, "Nguyễn Phú Sang", "Kho tài liệu, testset"),
    Task(
        "2.1",
        "Thu thập văn bản quy chế, quy định công khai",
        2,
        3,
        "Nguyễn Phú Sang",
        "data/raw, SOURCES.md",
    ),
    Task(
        "2.2",
        "Số hóa bằng Qwen2.5-VL, kiểm soát chất lượng OCR",
        3,
        6,
        "Nguyễn Phú Sang",
        "data/processed",
    ),
    Task(
        "2.3", "Làm sạch, chia đoạn theo Chương - Điều", 5, 7, "Nguyễn Phú Sang", "Module chunking"
    ),
    Task("2.4", "Phân tích dữ liệu khám phá (EDA)", 7, 8, "Nguyễn Phú Sang", "Biểu đồ EDA"),
    Task(
        "2.5",
        "Sinh và rà soát thủ công bộ kiểm thử",
        8,
        10,
        "Nguyễn Phú Sang, Ngô Gia Phú",
        "qa_testset.jsonl",
    ),
    Task("3", "Pipeline RAG và ứng dụng", 4, 11, "Đàm Công Trung", "Bản chạy end-to-end"),
    Task("3.1", "Pipeline LangChain + ChromaDB", 4, 7, "Ngô Gia Phú", "Module RAG"),
    Task(
        "3.2",
        "API FastAPI: hỏi đáp, streaming, tài liệu, phản hồi",
        6,
        9,
        "Đàm Công Trung",
        "Dịch vụ API",
    ),
    Task("3.3", "Giao diện web chatbot", 8, 11, "Đàm Công Trung", "Web chatbot"),
    Task("3.4", "Prompt registry (YAML, MLflow)", 9, 10, "Cung Duy Thanh", "Prompt có phiên bản"),
    Task("4", "Thực nghiệm so sánh mô hình", 10, 16, "Ngô Gia Phú", "Báo cáo thực nghiệm"),
    Task(
        "4.1",
        "So sánh 4 embedding; ChromaDB và FAISS",
        10,
        12,
        "Ngô Gia Phú",
        "Bảng so sánh embedding",
    ),
    Task(
        "4.2",
        "Thử nghiệm contextual chunk header",
        12,
        13,
        "Ngô Gia Phú, Nguyễn Phú Sang",
        "Kết quả thử nghiệm",
    ),
    Task("4.3", "So sánh 4 LLM bằng Ragas", 13, 15, "Ngô Gia Phú", "Bảng so sánh LLM"),
    Task(
        "4.4",
        "Chốt cấu hình, thiết lập quality gate",
        15,
        16,
        "Ngô Gia Phú, Cung Duy Thanh",
        "params.yaml, ngưỡng",
    ),
    Task("5", "LLMOps và triển khai", 9, 19, "Đàm Công Trung", "Hệ thống công khai"),
    Task(
        "5.1",
        "Docker Compose: API, MLflow, Prometheus, Grafana",
        9,
        12,
        "Đàm Công Trung",
        "docker-compose.yml",
    ),
    Task(
        "5.2",
        "Giám sát: chỉ số, dashboard, luật cảnh báo",
        11,
        14,
        "Cung Duy Thanh",
        "Dashboard Grafana",
    ),
    Task(
        "5.3",
        "CI/CD và workflow đánh giá Ragas",
        12,
        15,
        "Đàm Công Trung, Cung Duy Thanh",
        "GitHub Actions",
    ),
    Task(
        "5.4",
        "Triển khai Cloudflare Pages và reverse proxy",
        16,
        18,
        "Đàm Công Trung",
        "docqa-nhom10.pages.dev",
    ),
    Task("5.5", "Kiểm thử đầu cuối, sửa lỗi", 17, 19, "Cả nhóm", "Biên bản kiểm thử"),
    Task("6", "Tài liệu và báo cáo", 15, 20, "Cung Duy Thanh", "Bộ tài liệu"),
    Task(
        "6.1", "Báo cáo cuối khóa", 15, 20, "Cung Duy Thanh, cả nhóm", "Final Report (.docx, .pdf)"
    ),
    Task("6.2", "Slide trình bày", 18, 20, "Cung Duy Thanh, Đàm Công Trung", "Slide (.pptx, .pdf)"),
    Task(
        "6.3", "README hướng dẫn sử dụng, chạy, triển khai", 18, 19, "Đàm Công Trung", "README.md"
    ),
    Task(
        "6.4", "Rà soát và nộp sản phẩm", 20, 20, "Cung Duy Thanh", "Bộ sản phẩm nộp", "In-progress"
    ),
]


def working_dates() -> list:
    """Danh sách 20 ngày làm việc (bỏ thứ Bảy, Chủ nhật)."""
    from datetime import date, timedelta

    current = date.fromisoformat(PROJECT_START)
    days = []
    while len(days) < WORKING_DAYS:
        if current.weekday() < 5:
            days.append(current)
        current += timedelta(days=1)
    return days


def week_range(week: int) -> str:
    days = working_dates()[(week - 1) * 5 : week * 5]
    return f"{days[0]:%d/%m} - {days[-1]:%d/%m}"
