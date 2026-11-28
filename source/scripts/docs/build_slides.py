"""Dựng slide trình bày (.pptx + .pdf) cho dự án DocQA, có logo PTIT trên mọi slide.

Số liệu đọc từ source/reports/ (cùng nguồn với báo cáo).

Usage:
    python scripts/docs/build_slides.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Cm, Pt

sys.path.insert(0, str(Path(__file__).resolve().parent))

from office import to_pdf  # noqa: E402
from report_data import (  # noqa: E402
    CLASS_GROUP,
    COURSE,
    DEMO_URL,
    DOCS_DIR,
    FIGURES_DIR,
    LECTURER,
    MEMBERS,
    PLACE_DATE,
    PROJECT_TITLE_LINES,
    REPO_URL,
    SCREENSHOTS_DIR,
    SLIDES_FILE,
    TEAM_NAME,
    fmt,
    fmt_int,
    load_csv,
    load_json,
    load_params,
    pct,
)

LOGO = Path(__file__).resolve().parent / "assets" / "ptit_logo.png"
OUTPUT = DOCS_DIR / SLIDES_FILE
FONT = "Times New Roman"
BRAND = RGBColor(0xB3, 0x12, 0x1A)
DARK = RGBColor(0x1D, 0x23, 0x30)
MUTED = RGBColor(0x5B, 0x63, 0x70)
LIGHT_FILL = RGBColor(0xF4, 0xF5, 0xF7)
HEADER_FILL = RGBColor(0xE9, 0xEB, 0xEF)
WIDTH, HEIGHT = Cm(33.867), Cm(19.05)  # 16:9
MARGIN = Cm(1.6)
LLM_NAMES = {
    "llama3.1-8b": "Llama 3.1 8B",
    "mistral-7b": "Mistral 7B",
    "qwen3-8b": "Qwen3 8B",
    "gemini-flash": "Gemini 2.5 Flash",
}
EMB_NAMES = {
    "bge-m3": "BGE-M3",
    "openai-ada-002": "OpenAI ada-002",
    "phobert": "PhoBERT",
    "multilingual-e5": "multilingual-e5",
}


def emb_label(key: str) -> str:
    base, _, suffix = key.partition("+")
    return EMB_NAMES.get(base, base) + (" + header" if suffix else "")


class Deck:
    def __init__(self) -> None:
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = WIDTH, HEIGHT
        self.blank = self.prs.slide_layouts[6]
        self.count = 0

    # ---------- primitives ----------
    def text(
        self,
        slide,
        left,
        top,
        width,
        height,
        lines,
        size=20,
        color=DARK,
        bold=False,
        align=PP_ALIGN.LEFT,
        anchor=MSO_ANCHOR.TOP,
        bullet=False,
        spacing=6,
    ):
        box = slide.shapes.add_textbox(left, top, width, height)
        frame = box.text_frame
        frame.word_wrap = True
        frame.vertical_anchor = anchor
        frame.margin_left = frame.margin_right = Cm(0.1)
        for index, line in enumerate([lines] if isinstance(lines, str) else lines):
            para = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            para.alignment = align
            para.space_after = Pt(spacing)
            run = para.add_run()
            run.text = f"-  {line}" if bullet else line
            run.font.name = FONT
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = color
        return box

    def slide(self, title: str | None = None):
        slide = self.prs.slides.add_slide(self.blank)
        self.count += 1
        if title is None:
            return slide
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Cm(0.45), HEIGHT)
        bar.fill.solid()
        bar.fill.fore_color.rgb = BRAND
        bar.line.fill.background()
        self.text(
            slide,
            MARGIN,
            Cm(0.8),
            WIDTH - Cm(6),
            Cm(1.8),
            title,
            size=30,
            bold=True,
            color=BRAND,
            anchor=MSO_ANCHOR.MIDDLE,
        )
        slide.shapes.add_picture(str(LOGO), WIDTH - Cm(3.1), Cm(0.6), height=Cm(2.0))
        line = slide.shapes.add_connector(1, MARGIN, Cm(2.85), WIDTH - MARGIN, Cm(2.85))
        line.line.color.rgb = HEADER_FILL
        line.line.width = Pt(1.5)
        self.text(
            slide,
            MARGIN,
            HEIGHT - Cm(1.2),
            Cm(20),
            Cm(0.8),
            f"{CLASS_GROUP}  |  DocQA",
            size=11,
            color=MUTED,
        )
        self.text(
            slide,
            WIDTH - Cm(4),
            HEIGHT - Cm(1.2),
            Cm(2.4),
            Cm(0.8),
            str(self.count),
            size=11,
            color=MUTED,
            align=PP_ALIGN.RIGHT,
        )
        return slide

    def picture(self, slide, path: Path, left, top, width=None, height=None):
        if not path.exists():
            raise FileNotFoundError(path)
        return slide.shapes.add_picture(str(path), left, top, width=width, height=height)

    def picture_fit(self, slide, path: Path, left, top, max_w, max_h):
        """Chèn ảnh vừa khung (giữ tỉ lệ), căn giữa trong khung."""
        from PIL import Image

        with Image.open(path) as image:
            ratio = image.width / image.height
        width, height = max_w, int(max_w / ratio)
        if height > max_h:
            height, width = max_h, int(max_h * ratio)
        return self.picture(
            slide,
            path,
            left + (max_w - width) // 2,
            top + (max_h - height) // 2,
            width=width,
            height=height,
        )

    def table(
        self, slide, left, top, width, header, rows, col_widths=None, size=14, highlight_row=None
    ):
        shape = slide.shapes.add_table(
            len(rows) + 1, len(header), left, top, width, Cm(1.0) * (len(rows) + 1)
        )
        grid = shape.table
        if col_widths:
            for index, value in enumerate(col_widths):
                grid.columns[index].width = Cm(value)
        for r, values in enumerate([header] + rows):
            for c, value in enumerate(values):
                cell = grid.cell(r, c)
                cell.text = str(value)
                cell.margin_left = cell.margin_right = Cm(0.15)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                para = cell.text_frame.paragraphs[0]
                para.alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER
                run = para.runs[0]
                run.font.name = FONT
                run.font.size = Pt(size)
                run.font.bold = r == 0 or (highlight_row is not None and r == highlight_row + 1)
                run.font.color.rgb = DARK
                cell.fill.solid()
                if r == 0:
                    cell.fill.fore_color.rgb = HEADER_FILL
                elif highlight_row is not None and r == highlight_row + 1:
                    cell.fill.fore_color.rgb = RGBColor(0xFB, 0xE9, 0xEA)
                else:
                    cell.fill.fore_color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        return grid

    def card(self, slide, left, top, width, height, title, body, size=16):
        shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
        shape.adjustments[0] = 0.06
        shape.fill.solid()
        shape.fill.fore_color.rgb = LIGHT_FILL
        shape.line.color.rgb = HEADER_FILL
        self.text(
            slide,
            left + Cm(0.4),
            top + Cm(0.3),
            width - Cm(0.8),
            Cm(1.0),
            title,
            size=size + 2,
            bold=True,
            color=BRAND,
        )
        self.text(
            slide,
            left + Cm(0.4),
            top + Cm(1.4),
            width - Cm(0.8),
            height - Cm(1.6),
            body,
            size=size,
            bullet=isinstance(body, list),
            spacing=4,
        )

    def big_number(self, slide, left, top, value, label):
        self.text(
            slide,
            left,
            top,
            Cm(7),
            Cm(1.8),
            value,
            size=36,
            bold=True,
            color=BRAND,
            align=PP_ALIGN.CENTER,
        )
        self.text(
            slide,
            left,
            top + Cm(1.8),
            Cm(7),
            Cm(1.2),
            label,
            size=14,
            color=MUTED,
            align=PP_ALIGN.CENTER,
        )


def build() -> Deck:
    deck = Deck()
    params = load_params()
    eda = load_json("eda_stats.json")
    emb = load_csv("embedding_comparison")
    vdb = load_csv("vector_db_comparison")
    llm = load_csv("llm_comparison")
    gate = load_json("ragas/latest.json")
    champion = llm[llm["champion"] == "x"].iloc[0]
    champion_name = LLM_NAMES.get(champion["llm"], champion["llm"])
    best_emb = emb.iloc[0]
    content_w = WIDTH - 2 * MARGIN
    top = Cm(3.4)

    # 1. Bìa
    slide = deck.slide()
    deck.picture(slide, LOGO, (WIDTH - Cm(3.2)) // 2, Cm(1.0), height=Cm(4.0))
    deck.text(
        slide,
        0,
        Cm(5.2),
        WIDTH,
        Cm(1.6),
        ["HỌC VIỆN CÔNG NGHỆ BƯU CHÍNH VIỄN THÔNG", "BỘ MÔN PHÁT TRIỂN CÁC HỆ THỐNG THÔNG MINH"],
        size=16,
        color=DARK,
        align=PP_ALIGN.CENTER,
        spacing=2,
    )
    deck.text(
        slide,
        Cm(2),
        Cm(7.6),
        WIDTH - Cm(4),
        Cm(3.2),
        list(PROJECT_TITLE_LINES),
        size=30,
        bold=True,
        color=BRAND,
        align=PP_ALIGN.CENTER,
        spacing=4,
    )
    deck.text(
        slide,
        0,
        Cm(11.2),
        WIDTH,
        Cm(1.0),
        f"Báo cáo dự án cuối khóa - {COURSE}",
        size=18,
        color=DARK,
        align=PP_ALIGN.CENTER,
    )
    ordered = sorted(MEMBERS, key=lambda m: not m.is_leader)
    deck.text(
        slide,
        Cm(4),
        Cm(12.8),
        Cm(12),
        Cm(4.5),
        [f"Giảng viên: {LECTURER}", f"Lớp học phần: {CLASS_GROUP}", TEAM_NAME],
        size=16,
        color=DARK,
        spacing=4,
    )
    deck.text(
        slide,
        Cm(17.5),
        Cm(12.8),
        Cm(13),
        Cm(4.5),
        [f"{m.name} - {m.student_id}" + (" (Trưởng nhóm)" if m.is_leader else "") for m in ordered],
        size=16,
        color=DARK,
        spacing=4,
    )
    deck.text(
        slide,
        0,
        HEIGHT - Cm(1.6),
        WIDTH,
        Cm(1.0),
        PLACE_DATE,
        size=14,
        color=MUTED,
        align=PP_ALIGN.CENTER,
    )

    # 2. Nội dung
    slide = deck.slide("Nội dung trình bày")
    items = [
        "Bài toán và mục tiêu",
        "Dữ liệu và tiền xử lý",
        "Kiến trúc hệ thống RAG",
        "So sánh mô hình embedding và vector DB",
        "So sánh mô hình ngôn ngữ lớn (Ragas)",
        "LLMOps: CI/CD, prompt registry, đánh giá tự động, giám sát",
        "Giao diện và triển khai",
        "Kết luận và hướng phát triển",
    ]
    for index, item in enumerate(items):
        row, col = index % 4, index // 4
        left = MARGIN + col * Cm(15.5)
        y = top + Cm(0.6) + row * Cm(3.0)
        deck.text(
            slide, left, y, Cm(2), Cm(1.6), f"{index + 1:02d}", size=30, bold=True, color=BRAND
        )
        deck.text(slide, left + Cm(2.4), y + Cm(0.35), Cm(12.5), Cm(1.6), item, size=20)

    # 3. Bài toán
    slide = deck.slide("Bài toán và mục tiêu")
    deck.card(
        slide,
        MARGIN,
        top,
        Cm(14.6),
        Cm(12.2),
        "Bài toán",
        [
            "Quy chế, quy định dài hàng chục trang, nhiều văn bản chỉ có bản scan",
            "Thông tin rải rác ở nhiều Điều, dễ nhầm giữa các phiên bản (tuyển sinh 2025 và 2026)",
            "LLM thông thường không biết tài liệu nội bộ và có thể bịa thông tin",
        ],
        size=17,
    )
    deck.card(
        slide,
        MARGIN + Cm(15.2),
        top,
        Cm(15.4),
        Cm(12.2),
        "Mục tiêu",
        [
            "Chatbot trả lời bằng tiếng Việt, có trích dẫn văn bản - trang - Điều, biết từ chối",
            "CLO1: so sánh 4 embedding và 4 LLM, chọn phương án tối ưu",
            "CLO2: LangChain, ChromaDB/FAISS, Ragas; container, CI/CD",
            "LLMOps: prompt registry, quality gate, giám sát, triển khai *.pages.dev",
        ],
        size=17,
    )

    # 4. Dữ liệu
    slide = deck.slide("Dữ liệu: quy chế, quy định công khai của Học viện")
    deck.big_number(slide, MARGIN, top + Cm(0.2), str(eda["documents"]), "văn bản")
    deck.big_number(slide, MARGIN, top + Cm(3.4), str(eda["pages"]), "trang bản scan")
    deck.big_number(slide, MARGIN, top + Cm(6.6), fmt_int(eda["chunks"]), "chunk sau xử lý")
    deck.big_number(
        slide,
        MARGIN,
        top + Cm(9.8),
        f"{eda['testset'].get('in_scope', 0)} + {eda['testset'].get('out_of_scope', 0)}",
        "câu hỏi kiểm thử (trong + ngoài phạm vi)",
    )
    deck.picture_fit(
        slide,
        FIGURES_DIR / "eda_documents.png",
        MARGIN + Cm(7.5),
        top,
        content_w - Cm(7.5),
        Cm(12.5),
    )

    # 5. Tiền xử lý
    slide = deck.slide("Số hóa và tiền xử lý văn bản")
    steps = [
        (
            "OCR bằng VLM",
            "Qwen2.5-VL 7B chép lại từng trang scan; kiểm tra trang rỗng, dòng lặp, khung Điều rỗng rồi OCR lại",
        ),
        ("Làm sạch", "Chuẩn hóa Unicode NFC, bỏ số trang, ký hiệu định dạng, trang trống"),
        (
            "Chia đoạn",
            f"Ưu tiên tách tại Chương / Điều; {params['rag']['chunk_size']} ký tự, chồng lấn {params['rag']['chunk_overlap']}; gắn văn bản - trang - Điều",
        ),
        ("Contextual header", 'Thêm "tên văn bản - Điều" vào đầu mỗi chunk trước khi sinh vector'),
    ]
    for index, (title, body) in enumerate(steps):
        left = MARGIN + index * Cm(7.7)
        deck.card(
            slide, left, top + Cm(0.4), Cm(7.3), Cm(8.6), f"{index + 1}. {title}", body, size=15
        )
    deck.text(
        slide,
        MARGIN,
        top + Cm(9.6),
        content_w,
        Cm(2.6),
        [
            "Kết quả OCR: 275/278 trang có nội dung; bộ kiểm tra chất lượng khôi phục 26/29 trang lỗi",
            f"{pct(eda['chunk_with_article_ratio'])} chunk được gán Điều cụ thể để trích dẫn",
        ],
        size=16,
        bullet=True,
    )

    # 6. Kiến trúc
    slide = deck.slide("Kiến trúc tổng thể")
    deck.picture_fit(slide, FIGURES_DIR / "architecture.png", MARGIN, top, content_w, Cm(13.6))

    # 7. Luồng RAG
    slide = deck.slide("Luồng nạp tài liệu và luồng hỏi đáp")
    deck.picture_fit(slide, FIGURES_DIR / "rag_pipeline.png", MARGIN, top, content_w, Cm(13.6))

    # 8. Phương pháp đánh giá
    slide = deck.slide("Phương pháp đánh giá")
    deck.card(
        slide,
        MARGIN,
        top,
        Cm(9.8),
        Cm(12.4),
        "Testset",
        [
            "Lấy mẫu phân tầng theo văn bản, seed cố định",
            "GPT-4.1 mini sinh câu hỏi + đáp án chuẩn (không thuộc nhóm so sánh)",
            "Rà soát thủ công, loại câu kém",
            "Thêm câu hỏi ngoài phạm vi để đo khả năng từ chối",
        ],
        size=15,
    )
    deck.card(
        slide,
        MARGIN + Cm(10.3),
        top,
        Cm(9.8),
        Cm(12.4),
        "Truy xuất (embedding)",
        [
            "Hit@1, Hit@3, Hit@5",
            "MRR, nDCG@5",
            "Độ trễ truy vấn p50/p95",
            "Thời gian index",
        ],
        size=15,
    )
    deck.card(
        slide,
        MARGIN + Cm(20.6),
        top,
        Cm(10.0),
        Cm(12.4),
        "Sinh câu trả lời (Ragas)",
        [
            "Faithfulness, answer relevancy",
            "Context precision, context recall",
            "Tỉ lệ từ chối đúng / từ chối nhầm",
            "Độ trễ p50/p95 (ràng buộc p95 không quá 20 s)",
        ],
        size=15,
    )

    # 9. Embedding
    slide = deck.slide("So sánh mô hình embedding")
    rows = [
        [
            emb_label(r["embedding"]),
            fmt(r["hit@1"]),
            fmt(r["hit@5"]),
            fmt(r["mrr"]),
            fmt(r["ndcg@5"]),
            fmt(r["query_p50_ms"], 0),
        ]
        for _, r in emb.iterrows()
    ]
    deck.table(
        slide,
        MARGIN,
        top,
        Cm(16.5),
        ["Embedding", "Hit@1", "Hit@5", "MRR", "nDCG@5", "p50 (ms)"],
        rows,
        [5.5, 2.2, 2.2, 2.2, 2.2, 2.2],
        size=13,
        highlight_row=0,
    )
    base = emb[emb["embedding"] == "bge-m3"].iloc[0]
    deck.text(
        slide,
        MARGIN + Cm(17.3),
        top,
        Cm(13.3),
        Cm(12.4),
        [
            f"{emb_label(best_emb['embedding'])} tốt nhất: MRR {fmt(best_emb['mrr'])}, Hit@5 {fmt(best_emb['hit@5'])}",
            f"Contextual header nâng MRR của BGE-M3 từ {fmt(base['mrr'])} lên {fmt(best_emb['mrr'])}",
            "BGE-M3 vượt OpenAI ada-002, chạy cục bộ: không chi phí, dữ liệu không ra ngoài",
            "PhoBERT bị giới hạn 256 token nên mất phần cuối chunk dài",
        ],
        size=16,
        bullet=True,
        spacing=10,
    )

    # 10. Vector DB
    slide = deck.slide("ChromaDB và FAISS")
    chroma, faiss = vdb.iloc[0], vdb.iloc[1]
    deck.table(
        slide,
        MARGIN,
        top + Cm(0.5),
        content_w,
        ["Vector DB", "Tìm kiếm p50 (ms)", "Tìm kiếm p95 (ms)", "Trùng top-5"],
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
        [12.0, 6.2, 6.2, 6.2],
        size=16,
    )
    deck.text(
        slide,
        MARGIN,
        top + Cm(5.0),
        content_w,
        Cm(7),
        [
            f"FAISS nhanh hơn khoảng {fmt(chroma['search_p50_ms'] / faiss['search_p50_ms'], 1)} lần, kết quả gần như trùng khớp",
            "Cả hai dưới 2 ms - không đáng kể so với thời gian sinh câu trả lời (hàng giây)",
            "Chọn ChromaDB: lưu trữ bền vững, lọc theo siêu dữ liệu (xóa theo văn bản), tích hợp LangChain",
        ],
        size=18,
        bullet=True,
        spacing=12,
    )

    # 11. LLM table
    slide = deck.slide("So sánh mô hình ngôn ngữ lớn (Ragas)")
    champion_index = int(llm.index[llm["champion"] == "x"][0])
    rows = [
        [
            LLM_NAMES.get(r["llm"], r["llm"]),
            fmt(r["faithfulness"]),
            fmt(r["answer_relevancy"]),
            fmt(r["context_recall"]),
            fmt(r["refusal_accuracy"]),
            fmt(r["latency_p95_ms"] / 1000, 1),
            fmt(r["selection_score"], 4),
        ]
        for _, r in llm.iterrows()
    ]
    deck.table(
        slide,
        MARGIN,
        top,
        content_w,
        ["LLM", "Faithfulness", "Ans. relevancy", "Ctx. recall", "Từ chối đúng", "p95 (s)", "Điểm"],
        rows,
        [6.6, 4.0, 4.0, 4.0, 4.0, 3.0, 3.0],
        size=15,
        highlight_row=champion_index,
    )
    deck.text(
        slide,
        MARGIN,
        top + Cm(6.8),
        content_w,
        Cm(6),
        [
            f"Embedding cố định: {emb_label(best_emb['embedding'])}, top-{params['rag']['top_k']}, cùng prompt, nhiệt độ {fmt(params['rag']['temperature'], 1)}",
            "Điểm = 0,35 faithfulness + 0,25 relevancy + 0,20 từ chối đúng + 0,10 recall + 0,10 precision",
            "Chênh lệch dưới 0,01 điểm (nhỏ hơn sai số giám khảo) coi như hòa: ưu tiên p95 thấp hơn",
            f"Mô hình được chọn: {champion_name} - nhanh, trung thực nhất, chạy cục bộ không tốn phí",
        ],
        size=17,
        bullet=True,
        spacing=10,
    )

    # 12. LLM chart
    slide = deck.slide("Kết quả so sánh LLM")
    deck.picture_fit(slide, FIGURES_DIR / "cmp_llms_ragas.png", MARGIN, top, Cm(19), Cm(13))
    deck.picture_fit(
        slide,
        FIGURES_DIR / "cmp_llms_latency.png",
        MARGIN + Cm(19.4),
        top + Cm(1.5),
        Cm(11.2),
        Cm(10),
    )

    # 13. LLMOps
    slide = deck.slide("Quy trình LLMOps")
    deck.picture_fit(slide, FIGURES_DIR / "llmops_flow.png", MARGIN, top, Cm(18.5), Cm(13.4))
    deck.text(
        slide,
        MARGIN + Cm(19),
        top,
        Cm(11.6),
        Cm(13.4),
        [
            "CI/CD: ruff, pytest, build image GHCR, deploy Cloudflare Pages, cập nhật API",
            "Prompt registry: YAML có phiên bản + MLflow, alias production/staging",
            "Đánh giá Ragas hằng đêm và khi đổi prompt/tham số; quality gate chặn bản kém",
            "MLflow lưu mọi thí nghiệm; Prometheus + Grafana giám sát, cảnh báo",
        ],
        size=15,
        bullet=True,
        spacing=10,
    )

    # 14. Quality gate
    slide = deck.slide("Quality gate của cấu hình production")
    summary, thresholds = gate["summary"], gate["thresholds"]
    rows = [
        [
            name,
            fmt(summary[name]),
            fmt(minimum, 2),
            "Đạt" if summary[name] >= minimum else "Không đạt",
        ]
        for name, minimum in thresholds.items()
    ]
    deck.table(
        slide,
        MARGIN,
        top + Cm(0.4),
        Cm(18),
        ["Chỉ số", "Kết quả", "Ngưỡng", "Đánh giá"],
        rows,
        [6.6, 3.8, 3.8, 3.8],
        size=16,
    )
    deck.text(
        slide,
        MARGIN + Cm(19),
        top + Cm(0.4),
        Cm(11.6),
        Cm(12),
        [
            f"LLM: {LLM_NAMES.get(gate['llm'], gate['llm'])}, prompt {gate['prompt_version']}",
            f"{gate['samples']} câu hỏi trong testset",
            f"Từ chối đúng câu ngoài phạm vi: {pct(summary['refusal_accuracy'], 0)}",
            f"Độ trễ p50: {fmt(summary['latency_p50_ms'] / 1000, 1)} s",
            "Workflow báo đỏ nếu chỉ số dưới ngưỡng",
        ],
        size=16,
        bullet=True,
        spacing=10,
    )

    # 15-16. Giao diện
    slide = deck.slide("Giao diện chatbot")
    deck.picture_fit(slide, SCREENSHOTS_DIR / "chat_answer.png", MARGIN, top, Cm(20.5), Cm(13.4))
    deck.picture_fit(
        slide, SCREENSHOTS_DIR / "mobile.png", MARGIN + Cm(21.2), top, Cm(9.4), Cm(13.4)
    )
    slide = deck.slide("Trích dẫn nguồn và từ chối ngoài phạm vi")
    deck.picture_fit(slide, SCREENSHOTS_DIR / "chat_sources.png", MARGIN, top, Cm(15.1), Cm(13.4))
    deck.picture_fit(
        slide, SCREENSHOTS_DIR / "chat_refusal.png", MARGIN + Cm(15.5), top, Cm(15.1), Cm(13.4)
    )

    # 17. Giám sát
    slide = deck.slide("Giám sát vận hành")
    deck.picture_fit(slide, SCREENSHOTS_DIR / "grafana.png", MARGIN, top, Cm(20.5), Cm(13.4))
    deck.text(
        slide,
        MARGIN + Cm(21),
        top,
        Cm(9.6),
        Cm(13.4),
        [
            "Độ trễ từng giai đoạn: truy xuất, sinh, tổng",
            "Điểm liên quan top-1, độ dài câu trả lời",
            "Tỉ lệ lỗi, số câu hỏi theo LLM",
            "Phản hồi hữu ích / không hữu ích",
            "Cảnh báo: p95 trên 20 s, lỗi trên 10%, API ngừng",
        ],
        size=15,
        bullet=True,
        spacing=10,
    )

    # 18. Triển khai
    slide = deck.slide("Triển khai và địa chỉ sử dụng")
    deck.card(
        slide,
        MARGIN,
        top,
        Cm(15),
        Cm(12.4),
        "Quy trình triển khai",
        [
            "Docker Compose: API, MLflow, Prometheus, Grafana",
            "Web tĩnh trên Cloudflare Pages (CDN, HTTPS)",
            "Pages Function chuyển tiếp /api/* có khóa xác thực",
            "Gọi trực tiếp không có khóa bị từ chối (403)",
            "Script deploy: prepare, docker, pages, nginx, check",
        ],
        size=16,
    )
    deck.card(
        slide,
        MARGIN + Cm(15.6),
        top,
        Cm(15),
        Cm(12.4),
        "Địa chỉ",
        [
            f"Hệ thống: {DEMO_URL}",
            f"Mã nguồn: {REPO_URL}",
            "Tài liệu, slide: thư mục BaoCao trong repository",
            "Hướng dẫn chạy, triển khai: README.md",
        ],
        size=16,
    )

    # 19. Kết luận
    slide = deck.slide("Kết luận và hướng phát triển")
    deck.card(
        slide,
        MARGIN,
        top,
        Cm(15),
        Cm(12.4),
        "Kết quả đạt được",
        [
            "Chatbot công khai, trả lời có trích dẫn, biết từ chối",
            f"Chọn {emb_label(best_emb['embedding'])} + {champion_name} dựa trên số liệu",
            "Đánh giá Ragas tự động, quality gate trong CI",
            "LLMOps đầy đủ: Docker, CI/CD, MLflow, giám sát",
        ],
        size=16,
    )
    deck.card(
        slide,
        MARGIN + Cm(15.6),
        top,
        Cm(15),
        Cm(12.4),
        "Hướng phát triển",
        [
            "Hybrid search (BM25 + vector) và reranker",
            "Ưu tiên văn bản còn hiệu lực khi có nhiều phiên bản",
            "Hội thoại nhiều lượt, viết lại câu hỏi",
            "Mở rộng testset từ câu hỏi thực tế, phân quyền người dùng",
        ],
        size=16,
    )

    # 20. Cảm ơn
    slide = deck.slide()
    deck.picture(slide, LOGO, (WIDTH - Cm(3.2)) // 2, Cm(2.5), height=Cm(4.0))
    deck.text(
        slide,
        0,
        Cm(7.5),
        WIDTH,
        Cm(2),
        "Cảm ơn thầy cô và các bạn đã lắng nghe!",
        size=32,
        bold=True,
        color=BRAND,
        align=PP_ALIGN.CENTER,
    )
    deck.text(
        slide,
        0,
        Cm(10.2),
        WIDTH,
        Cm(3),
        [DEMO_URL, REPO_URL],
        size=18,
        color=DARK,
        align=PP_ALIGN.CENTER,
    )
    deck.text(
        slide,
        0,
        Cm(13.5),
        WIDTH,
        Cm(1.2),
        f"{TEAM_NAME}  |  {CLASS_GROUP}",
        size=16,
        color=MUTED,
        align=PP_ALIGN.CENTER,
    )
    return deck


def main() -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    deck = build()
    deck.prs.save(OUTPUT)
    to_pdf(OUTPUT)
    print(f"Đã dựng {OUTPUT} ({deck.count} slide) và PDF")


if __name__ == "__main__":
    main()
