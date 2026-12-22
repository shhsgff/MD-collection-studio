"""Open the original exporter's CSV, 1.0.1 files or current per-slot logs.
All edits go to copies. Original title and evidence stay in scans.jsonl.
"""

import csv
import re
from pathlib import Path

from capture_store import write_csv

COLUMNS = ("name", "normal", "glossy", "royal", "total", "review", "dustable")
LABELS = ("卡名", "普通", "闪卡", "皇家", "合计", "复核", "可分解")


def read_table(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not set(reader.fieldnames or ()) & {"name", "card_name", "Name"}:
            raise ValueError("没有找到卡名列。请选择库存或扫描明细 CSV。")
        return list(reader)


def normalize(row):
    title = row.get("name") or row.get("card_name") or row.get("Name", "")
    # From gui-new.py parse_copies, preserving unknowns rather than inventing 0.
    if "Copies" in row:
        match = re.fullmatch(r"\s*(\d+)\s*\[Basic (\d+), Glossy (\d+), Royal (\d+)\]\s*", row["Copies"])
        total, normal, glossy, royal = match.groups() if match else ("",) * 4
    else:
        normal, glossy, royal = (row.get(k, "") for k in COLUMNS[1:4])
        total = row.get("total", row.get("estimated_total", ""))
        if (
            total == ""
            and all(str(n).isdigit() for n in (normal, glossy, royal))
            and row.get("count_source", "triple") == "triple"
        ):
            total = sum(int(n) for n in (normal, glossy, royal))
    flag = row.get("review", row.get("review_variants", "NO"))
    if row.get("status", "OK") != "OK" or not title or total == "":
        flag = "YES"
    return dict(
        zip(
            COLUMNS,
            (title, normal, glossy, royal, total, flag, row.get("dustable", row.get("Dustable", ""))),
        )
    )


def export(path, entries):
    if Path(path).suffix.lower() == ".csv":
        write_csv(Path(path), COLUMNS, entries)
        return
    from openpyxl import Workbook
    from openpyxl.styles import PatternFill, Font
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    sheet = wb.active
    sheet.title = "卡牌库存"
    sheet.freeze_panes = "B2"
    sheet.append(LABELS)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="21445C")
    for entry in entries:
        sheet.append(
            [
                str(entry[c]) if c == "name" or not str(entry[c]).isdigit() else int(entry[c])
                for c in COLUMNS
            ]
        )
        sheet.cell(sheet.max_row, 1).data_type = "s"
        for cell in sheet[sheet.max_row]:
            if cell.data_type == "f":
                cell.data_type = "s"
    sheet.auto_filter.ref = sheet.dimensions
    for idx, values in enumerate(sheet.iter_cols(values_only=True), 1):
        width = max(len(str(v)) for v in values)
        sheet.column_dimensions[get_column_letter(idx)].width = min(72, max(12, width + 4))
    wb.save(path)
