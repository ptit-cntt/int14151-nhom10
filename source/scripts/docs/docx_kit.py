"""Tiện ích dựng văn bản .docx theo thể thức trình bày văn bản tiếng Việt.

Quy ước áp dụng cho báo cáo:
- Khổ A4, lề trên 2 cm, dưới 2 cm, trái 3 cm, phải 2 cm.
- Phông Times New Roman, cỡ 13, giãn dòng 1,3; đoạn văn căn đều hai bên, thụt đầu dòng 1 cm.
- Tên bảng đặt phía trên bảng, tên hình đặt phía dưới hình, đánh số theo chương.
- Chỉ dùng ký tự văn bản thông thường (gạch đầu dòng "-", "+"), không dùng biểu tượng.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from pathlib import Path

from docx.document import Document as DocumentObject
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import (
    WD_ALIGN_PARAGRAPH,
    WD_BREAK,
    WD_LINE_SPACING,
    WD_TAB_ALIGNMENT,
    WD_TAB_LEADER,
)
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.styles import BabelFish
from PIL import Image

FONT = "Times New Roman"
BODY_SIZE = 13
TABLE_SIZE = 12
LINE_SPACING = 1.3
FIRST_LINE_INDENT = Cm(1)
TEXT_WIDTH_CM = 16.0  # 21 - 3 - 2
KEEP_TABLE_MAX_ROWS = 15  # bảng tới chừng này dòng thì không cho tách trang
MAX_FIGURE_HEIGHT_CM = 17.0  # chừa chỗ cho chú thích và dòng văn bản trên cùng trang
FIGURE_STYLE = "Chú thích hình"
TABLE_STYLE = "Chú thích bảng"
FRONT_TITLE_STYLE = "Tiêu đề phần mở đầu"
BLACK = RGBColor(0, 0, 0)
HEADER_FILL = "D9D9D9"


def set_font(target, size: float | None = None, bold=None, italic=None) -> None:
    """Đặt font cho run/style, gồm cả eastAsia để chữ Việt không bị đổi phông."""
    font = target.font
    font.name = FONT
    font.color.rgb = BLACK
    if size is not None:
        font.size = Pt(size)
    if bold is not None:
        font.bold = bold
    if italic is not None:
        font.italic = italic
    element = target.element if hasattr(target, "element") else target._element
    rpr = element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    for attribute in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(attribute), FONT)
    for attribute in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        fonts.attrib.pop(qn(attribute), None)


def _paragraph_style(doc, name: str, base: str = "Normal"):
    styles = doc.styles
    internal = BabelFish.ui2internal(name)
    for style in styles:
        if style.name == name:
            # Mẫu bìa do trình soạn thảo khác Word tạo ghi w:name="Heading 1" thay vì tên chuẩn
            # "heading 1": python-docx tra không thấy và Word không coi là style đề mục có sẵn
            style.element.name_val = internal
            return style
    style = styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    style.base_style = styles[base]
    return style


def _set_outline_level(style, level: int) -> None:
    ppr = style.element.get_or_add_pPr()
    for existing in ppr.findall(qn("w:outlineLvl")):
        ppr.remove(existing)
    outline = OxmlElement("w:outlineLvl")
    outline.set(qn("w:val"), str(level))
    ppr.append(outline)


def setup_styles(doc: DocumentObject) -> None:
    normal = doc.styles["Normal"]
    set_font(normal, BODY_SIZE, bold=False, italic=False)
    fmt = normal.paragraph_format
    fmt.line_spacing = LINE_SPACING
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(6)

    heading_specs = {
        "Heading 1": (14, True, False, Pt(12), Pt(12)),
        "Heading 2": (13, True, False, Pt(10), Pt(6)),
        "Heading 3": (13, True, True, Pt(6), Pt(6)),
    }
    for level, (name, (size, bold, italic, before, after)) in enumerate(heading_specs.items()):
        # Mẫu bìa không khai báo sẵn style Heading -> tạo mới, gán outline level cho mục lục
        style = _paragraph_style(doc, name)
        _set_outline_level(style, level)
        set_font(style, size, bold=bold, italic=italic)
        style.paragraph_format.space_before = before
        style.paragraph_format.space_after = after
        style.paragraph_format.line_spacing = LINE_SPACING
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.first_line_indent = Cm(0)
        style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        # Chương (Heading 1) luôn bắt đầu ở trang mới
        style.paragraph_format.page_break_before = level == 0

    for name, italic, bold in ((FIGURE_STYLE, True, False), (TABLE_STYLE, False, True)):
        style = _paragraph_style(doc, name)
        set_font(style, BODY_SIZE - 1, bold=bold, italic=italic)
        style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        style.paragraph_format.first_line_indent = Cm(0)
        style.paragraph_format.space_before = Pt(6)
        style.paragraph_format.space_after = Pt(8)
        style.paragraph_format.keep_with_next = name == TABLE_STYLE

    front = _paragraph_style(doc, FRONT_TITLE_STYLE)
    set_font(front, 14, bold=True)
    front.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    front.paragraph_format.space_after = Pt(18)

    for level in (1, 2, 3):
        style = _paragraph_style(doc, f"TOC {level}")
        set_font(style, BODY_SIZE, bold=level == 1)
        style.paragraph_format.left_indent = Cm(0.6 * (level - 1))
        style.paragraph_format.space_after = Pt(3)
        style.paragraph_format.first_line_indent = Cm(0)


# ---------------- Đoạn văn ----------------
def paragraph(doc, text: str = "", *, indent=True, align="justify", style=None, size=None):
    """Đoạn văn thường; hỗ trợ **in đậm** và *in nghiêng* đơn giản trong text."""
    para = doc.add_paragraph(style=style)
    fmt = para.paragraph_format
    fmt.first_line_indent = FIRST_LINE_INDENT if indent else Cm(0)
    fmt.alignment = {
        "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
    }[align]
    add_rich_text(para, text, size=size)
    return para


_MARKUP = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*)")


def add_rich_text(para, text: str, size=None, bold=None) -> None:
    for token in _MARKUP.split(text):
        if not token:
            continue
        if token.startswith("**"):
            run = para.add_run(token[2:-2])
            set_font(run, size, bold=True)
        elif token.startswith("*"):
            run = para.add_run(token[1:-1])
            set_font(run, size, italic=True, bold=bold)
        else:
            run = para.add_run(token)
            set_font(run, size, bold=bold)


def bullets(doc, items: list[str], level: int = 1) -> None:
    """Gạch đầu dòng theo thể thức văn bản: cấp 1 dùng "-", cấp 2 dùng "+"."""
    marker = "-" if level == 1 else "+"
    for item in items:
        para = doc.add_paragraph()
        fmt = para.paragraph_format
        fmt.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        fmt.left_indent = Cm(1.0 + 0.75 * (level - 1))
        fmt.first_line_indent = Cm(-0.5)
        fmt.space_after = Pt(3)
        add_rich_text(para, f"{marker} {item}")


def heading(doc, text: str, level: int):
    para = doc.add_heading(level=level)
    run = para.add_run(text)
    set_font(run)
    return para


def page_break(doc) -> None:
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


# ---------------- Bảng, hình ----------------
@dataclass
class Numbering:
    """Đánh số hình/bảng theo chương: Hình 2.1, Bảng 3.2..."""

    chapter: int = 0
    figures: int = 0
    tables: int = 0
    figure_captions: list[str] = field(default_factory=list)
    table_captions: list[str] = field(default_factory=list)

    def next_chapter(self) -> None:
        self.chapter += 1
        self.figures = 0
        self.tables = 0


def _shade(cell, fill: str) -> None:
    tc_pr = cell._element.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), fill)
    tc_pr.append(shading)


def _cell_text(cell, text: str, bold=False, align=WD_ALIGN_PARAGRAPH.LEFT) -> None:
    cell.text = ""
    lines = str(text).split("\n")
    for index, line in enumerate(lines):
        para = cell.paragraphs[0] if index == 0 else cell.add_paragraph()
        para.paragraph_format.first_line_indent = Cm(0)
        para.paragraph_format.line_spacing = 1.1
        para.paragraph_format.space_after = Pt(2)
        para.paragraph_format.alignment = align
        add_rich_text(para, line, size=TABLE_SIZE, bold=bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def table(
    doc,
    numbering: Numbering,
    caption: str,
    header: list[str],
    rows: list[list],
    widths_cm: list[float] | None = None,
    numeric_columns: set[int] | None = None,
):
    numbering.tables += 1
    label = f"Bảng {numbering.chapter}.{numbering.tables}. {caption}"
    numbering.table_captions.append(label)
    doc.add_paragraph(label, style=TABLE_STYLE)
    grid = doc.add_table(rows=1 + len(rows), cols=len(header))
    grid.style = "Table Grid"
    grid.alignment = WD_TABLE_ALIGNMENT.CENTER
    numeric_columns = numeric_columns or set()
    for col, title in enumerate(header):
        cell = grid.rows[0].cells[col]
        _cell_text(cell, title, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
        _shade(cell, HEADER_FILL)
    # Lặp lại hàng tiêu đề khi bảng sang trang
    tr_pr = grid.rows[0]._tr.get_or_add_trPr()
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    tr_pr.append(repeat)
    for r, values in enumerate(rows, start=1):
        for col, value in enumerate(values):
            align = WD_ALIGN_PARAGRAPH.CENTER if col in numeric_columns else WD_ALIGN_PARAGRAPH.LEFT
            _cell_text(grid.rows[r].cells[col], value, align=align)
    if widths_cm:
        for row in grid.rows:
            for col, width in enumerate(widths_cm):
                row.cells[col].width = Cm(width)
    _keep_table_together(grid, keep_whole=len(rows) <= KEEP_TABLE_MAX_ROWS)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return grid


def _keep_table_together(grid, keep_whole: bool) -> None:
    """Không cắt ngang một dòng bảng; bảng ngắn thì giữ trọn trên một trang.

    Giữ trọn bảng bằng keep_with_next cho mọi dòng trừ dòng cuối (cách Word quy ước).
    """
    last = len(grid.rows) - 1
    for index, row in enumerate(grid.rows):
        tr_pr = row._tr.get_or_add_trPr()
        cant_split = OxmlElement("w:cantSplit")
        cant_split.set(qn("w:val"), "true")
        tr_pr.append(cant_split)
        if keep_whole and index < last:
            for cell in row.cells:
                for para in cell.paragraphs:
                    para.paragraph_format.keep_with_next = True


def fit_width_cm(image: Path, width_cm: float) -> float:
    """Chiều rộng ảnh sao cho không vượt khổ chữ và chiều cao không quá MAX_FIGURE_HEIGHT_CM.

    Ảnh chụp dọc (vd thanh bên giao diện) nếu chỉ co theo chiều rộng sẽ tràn hết trang và đẩy
    chú thích sang trang sau.
    """
    with Image.open(image) as img:
        aspect = img.height / img.width
    width = min(width_cm, TEXT_WIDTH_CM)
    return min(width, MAX_FIGURE_HEIGHT_CM / aspect)


def figure(doc, numbering: Numbering, image: Path, caption: str, width_cm: float = 15.5):
    numbering.figures += 1
    label = f"Hình {numbering.chapter}.{numbering.figures}. {caption}"
    numbering.figure_captions.append(label)
    para = doc.add_paragraph()
    para.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.first_line_indent = Cm(0)
    para.paragraph_format.keep_with_next = True
    para.add_run().add_picture(str(image), width=Cm(fit_width_cm(image, width_cm)))
    doc.add_paragraph(label, style=FIGURE_STYLE)
    return label


# ---------------- Field: mục lục, số trang ----------------
def _field_run(para, kind: str, instr: str | None = None):
    run = para.add_run()
    char = OxmlElement("w:fldChar")
    char.set(qn("w:fldCharType"), kind)
    if kind == "begin":
        char.set(qn("w:dirty"), "false")
    run._r.append(char)
    if instr:
        instr_run = para.add_run()
        text = OxmlElement("w:instrText")
        text.set(qn("xml:space"), "preserve")
        text.text = f" {instr} "
        instr_run._r.append(text)
    return run


def toc_field(doc, instruction: str, entries: list[tuple[int, str, str]]) -> None:
    """Chèn field TOC kèm kết quả đã tính sẵn (số trang lấy từ lượt dựng PDF trước).

    Word vẫn nhận đây là mục lục thật (Update Field được); OnlyOffice/PDF hiển thị
    ngay phần kết quả mà không cần cập nhật field.
    """
    if not entries:
        entries = [(1, "(Mục lục sẽ được cập nhật)", "")]
    for index, (level, text, page) in enumerate(entries):
        para = doc.add_paragraph(style=f"TOC {level}")
        para.paragraph_format.tab_stops.add_tab_stop(
            Cm(TEXT_WIDTH_CM), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS
        )
        if index == 0:
            _field_run(para, "begin", instruction)
            _field_run(para, "separate")
        run = para.add_run(f"{text}\t{page}")
        set_font(
            run, BODY_SIZE, bold=level == 1 and "TOC" in instruction and "\\t" not in instruction
        )
        if index == len(entries) - 1:
            _field_run(para, "end")


def _page_field(para, instr: str = "PAGE") -> None:
    _field_run(para, "begin", instr)
    _field_run(para, "separate")
    run = para.add_run("1")
    set_font(run, 12)
    _field_run(para, "end")


def new_section(doc, number_format: str | None, start: int | None = 1):
    """Sang trang + section mới: lề theo thể thức, số trang ở giữa chân trang."""
    section = doc.add_section(WD_SECTION.NEW_PAGE)
    configure_page(section)
    sect_pr = section._sectPr
    for old in sect_pr.findall(qn("w:pgNumType")):
        sect_pr.remove(old)
    title_pg = sect_pr.find(qn("w:titlePg"))
    if title_pg is not None:
        sect_pr.remove(title_pg)
    section.different_first_page_header_footer = False
    section.footer.is_linked_to_previous = False
    section.header.is_linked_to_previous = False
    for part in (section.header, section.footer):
        for para in part.paragraphs:
            para.clear()
    if number_format:
        page_type = OxmlElement("w:pgNumType")
        page_type.set(qn("w:fmt"), number_format)
        if start is not None:
            page_type.set(qn("w:start"), str(start))
        sect_pr.append(page_type)
        footer_para = section.footer.paragraphs[0]
        footer_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _page_field(footer_para)
    return section


def configure_page(section) -> None:
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(3.0)
    section.right_margin = Cm(2.0)
    section.header_distance = Cm(1.0)
    section.footer_distance = Cm(1.0)


def replace_in_paragraph(para, old: str, new: str) -> bool:
    """Thay text trong paragraph (kể cả khi bị tách nhiều run), giữ định dạng run đầu."""
    if old not in para.text:
        return False
    runs = [r for r in para.runs if r.text]
    full = "".join(r.text for r in runs)
    full = full.replace(old, new)
    runs[0].text = full
    for run in runs[1:]:
        run.text = ""
    return True


def clone_paragraph_after(para, text: str):
    """Nhân bản 1 dòng (giữ định dạng) ngay sau para, dùng cho danh sách thành viên."""
    new_p = copy.deepcopy(para._p)
    para._p.addnext(new_p)
    from docx.text.paragraph import Paragraph

    clone = Paragraph(new_p, para._parent)
    runs = [r for r in clone.runs if r.text]
    runs[0].text = text
    for run in runs[1:]:
        run.text = ""
    return clone


def remove_paragraph(para) -> None:
    para._p.getparent().remove(para._p)


def line_spacing_exact(para, points: float) -> None:
    para.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    para.paragraph_format.line_spacing = Pt(points)
