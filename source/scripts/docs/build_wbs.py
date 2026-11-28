"""Điền mẫu Project_Work Breakdown Structure.xlsx cho dự án DocQA.

Giữ nguyên bố cục mẫu (cột Task theo cấp B-E, Start/End, Responsibility, Deliverable,
Task Status, Gantt D1-D20 theo W1-W4); đổi phông sang Times New Roman.

Usage:
    python scripts/docs/build_wbs.py
"""

from __future__ import annotations

import sys
from datetime import datetime, time
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

sys.path.insert(0, str(Path(__file__).resolve().parent))

from report_data import (  # noqa: E402
    DOCS_DIR,
    PROJECT_TITLE,
    TASKS,
    TEAM_NAME,
    TEMPLATES_DIR,
    working_dates,
)

TEMPLATE = TEMPLATES_DIR / "Project_Work Breakdown Structure.xlsx"
OUTPUT = DOCS_DIR / "Project_Work Breakdown Structure.xlsx"
FONT_NAME = "Times New Roman"
FIRST_TASK_ROW = 14
LAST_TASK_ROW = 45
TASK_COLUMNS = "BCDE"  # cấp 1 ở cột B, cấp 2 ở C...
FIRST_DAY_COLUMN = 11  # cột K = D1
STATUS_FILLS = {
    "Done": "FF8FC9A1",
    "In-progress": "FFF6D37A",
    "Delayed": "FFE8898A",
}


def as_datetime(day) -> datetime:
    return datetime.combine(day, time())


def main() -> None:
    workbook = openpyxl.load_workbook(TEMPLATE)
    sheet = workbook.active
    dates = working_dates()

    # Phông Times New Roman cho toàn bộ vùng dữ liệu, giữ cỡ chữ/đậm của mẫu
    for row in sheet.iter_rows(min_row=1, max_row=LAST_TASK_ROW, max_col=31):
        for cell in row:
            font = cell.font
            cell.font = Font(
                name=FONT_NAME,
                size=font.sz,
                bold=font.b,
                italic=font.i,
                color=font.color,
            )

    sheet["B2"] = "Bảng phân rã công việc (WBS) - Dự án DocQA"
    sheet["E7"].number_format = "dd/mm/yyyy"
    sheet["E8"] = TEAM_NAME
    sheet["E9"] = PROJECT_TITLE
    for cell in ("E8", "E9"):
        sheet[cell].number_format = "General"
        sheet[cell].alignment = Alignment(wrap_text=False, vertical="center")
    # Chú giải trạng thái dùng màu giống thanh Gantt
    for row, status in enumerate(STATUS_FILLS, start=3):
        sheet.cell(row=row, column=10).fill = PatternFill("solid", fgColor=STATUS_FILLS[status])

    for offset, day in enumerate(dates):
        cell = sheet.cell(row=13, column=FIRST_DAY_COLUMN + offset)
        cell.value = as_datetime(day)
        cell.number_format = "dd/mm"

    # Xóa dữ liệu mẫu trong vùng task
    for row in range(FIRST_TASK_ROW, LAST_TASK_ROW + 1):
        for column in range(2, FIRST_DAY_COLUMN + len(dates)):
            cell = sheet.cell(row=row, column=column)
            cell.value = None
            if column >= FIRST_DAY_COLUMN:
                cell.fill = PatternFill(fill_type=None)

    if len(TASKS) > LAST_TASK_ROW - FIRST_TASK_ROW + 1:
        raise ValueError("Số task vượt số dòng của mẫu WBS")
    for index, task in enumerate(TASKS):
        row = FIRST_TASK_ROW + index
        column = 2 + task.level
        name_cell = sheet.cell(row=row, column=column, value=f"{task.wbs}. {task.name}")
        name_cell.font = Font(name=FONT_NAME, size=11, bold=task.level == 0)
        start, end = dates[task.start_day - 1], dates[task.end_day - 1]
        for col, value in ((6, as_datetime(start)), (7, as_datetime(end))):
            cell = sheet.cell(row=row, column=col, value=value)
            cell.number_format = "dd/mm/yyyy"
            cell.alignment = Alignment(horizontal="center", vertical="center")
        sheet.cell(row=row, column=8, value=task.owner).alignment = Alignment(
            wrap_text=True, vertical="center"
        )
        sheet.cell(row=row, column=9, value=task.deliverable).alignment = Alignment(
            wrap_text=True, vertical="center"
        )
        status_cell = sheet.cell(row=row, column=10, value=task.status)
        status_cell.alignment = Alignment(horizontal="center", vertical="center")
        fill = PatternFill("solid", fgColor=STATUS_FILLS[task.status])
        for day in range(task.start_day, task.end_day + 1):
            sheet.cell(row=row, column=FIRST_DAY_COLUMN + day - 1).fill = fill
        sheet.row_dimensions[row].height = 30 if len(task.owner) > 18 else 17.1

    sheet.column_dimensions["H"].width = 22
    sheet.column_dimensions["I"].width = 26
    sheet.title = "WBS"
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    workbook.save(OUTPUT)
    print(f"Đã dựng {OUTPUT} ({len(TASKS)} công việc)")


if __name__ == "__main__":
    main()
