#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""根据待明确事项 JSON 生成客户决策用 Excel。

用法：
    python build_decisions_xlsx.py pending.json 项目名_待明确事项决策表.xlsx
    python build_decisions_xlsx.py pending.json 决策表.xlsx --title "XX项目待明确事项决策表"

JSON 支持三种形态：
    1. [ {...}, {...} ]                 直接是待明确事项数组
    2. { "pending": [ ... ] }
    3. { "PENDING": [ ... ] }

依赖：openpyxl
"""

import argparse
import json
import math
import sys
from pathlib import Path

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
except ImportError:
    sys.exit("缺少 openpyxl。请先执行：pip install openpyxl")


COLUMNS = [
    ("序号", 6),
    ("应用名称", 14),
    ("表单名称", 22),
    ("需求来源", 32),
    ("业务场景", 46),
    ("待明确问题", 30),
    ("建议方案", 46),
    ("不确认的影响", 32),
    ("用户决策", 14),
    ("决策备注", 24),
]

DECISION_OPTIONS = ["采纳建议", "不采纳", "改用其他方案", "暂缓"]

HEADER_FILL = PatternFill("solid", fgColor="1F3864")
TITLE_FONT = Font(name="Microsoft YaHei", size=16, bold=True, color="1F1F1F")
SUB_FONT = Font(name="Microsoft YaHei", size=10, color="666666")
HEAD_FONT = Font(name="Microsoft YaHei", size=10.5, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Microsoft YaHei", size=10, color="262626")
DECISION_FONT = Font(name="Microsoft YaHei", size=10, color="7F6000")
FILL_ALT = PatternFill("solid", fgColor="F7F7F3")
FILL_DECISION = PatternFill("solid", fgColor="FFF2CC")
FILL_HEAD = PatternFill("solid", fgColor="F1F1EC")

THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP_TOP = Alignment(horizontal="left", vertical="top", wrap_text=True)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)

FIELDS = ["app", "form", "origin", "background", "question", "proposal", "impact"]


def load_pending(path):
    raw = Path(path).read_text(encoding="utf-8-sig")
    data = json.loads(raw)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("pending", "PENDING", "items", "data"):
            if isinstance(data.get(key), list):
                return data[key]
    raise ValueError("JSON 里没有找到待明确事项数组（支持顶层数组、pending、PENDING）")


def clean(value):
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    return text.strip()


def text_width(text):
    """按 Excel 列宽单位估算文本宽度：ASCII 记 1，中文等宽字符记 2。"""
    return sum(1 if ord(ch) < 128 else 2 for ch in text)


def estimate_lines(text, width):
    """按列宽粗略估算换行后的行数，用于设置行高。"""
    if not text:
        return 1
    chars_per_line = max(8, int(width * 0.95))
    lines = 0
    for part in text.split("\n"):
        lines += max(1, math.ceil(text_width(part) / chars_per_line))
    return lines


def build_workbook(rows, title):
    wb = Workbook()
    ws = wb.active
    ws.title = "待明确事项"
    ws.sheet_view.showGridLines = False

    last_col = len(COLUMNS)
    last_letter = get_column_letter(last_col)

    # 标题与说明
    ws.merge_cells(f"A1:{last_letter}1")
    ws["A1"] = title
    ws["A1"].font = TITLE_FONT
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 30

    ws.merge_cells(f"A2:{last_letter}2")
    ws["A2"] = (
        "说明：以下事项在现有材料里没有形成唯一结论，暂未写入执行步骤。"
        "请在「用户决策」列选择处理方式，并在「决策备注」列写下补充口径；"
        "填完后请把本表回传，我会据此更新执行清单。"
    )
    ws["A2"].font = SUB_FONT
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 32

    ws.row_dimensions[3].height = 6

    header_row = 4
    for idx, (name, width) in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=header_row, column=idx, value=name)
        cell.font = HEAD_FONT
        cell.fill = HEADER_FILL
        cell.alignment = CENTER
        cell.border = BORDER
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.row_dimensions[header_row].height = 28

    first_data_row = header_row + 1
    for offset, item in enumerate(rows):
        row = first_data_row + offset
        values = [offset + 1] + [clean(item.get(field, "")) for field in FIELDS] + ["", ""]
        max_lines = 1
        for idx, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=idx, value=value)
            cell.border = BORDER
            cell.font = BODY_FONT
            cell.alignment = CENTER if idx == 1 else WRAP_TOP
            if offset % 2 == 1:
                cell.fill = FILL_ALT
            if idx >= last_col - 1:
                cell.fill = FILL_DECISION
                cell.font = DECISION_FONT
            if idx == 1:
                continue
            max_lines = max(max_lines, estimate_lines(value, COLUMNS[idx - 1][1]))
        ws.row_dimensions[row].height = min(300, max(34, max_lines * 17 + 8))

    last_row = first_data_row + len(rows) - 1

    # 决策下拉
    if rows:
        dv = DataValidation(
            type="list",
            formula1='"' + ",".join(DECISION_OPTIONS) + '"',
            allow_blank=True,
            showErrorMessage=True,
            errorTitle="请选择预设选项",
            error="请从下拉中选择：采纳建议 / 不采纳 / 改用其他方案 / 暂缓。补充说明写「决策备注」。",
        )
        ws.add_data_validation(dv)
        dv.add(f"I{first_data_row}:I{last_row}")

    # 冻结、筛选、打印
    ws.freeze_panes = f"B{first_data_row}"
    ws.auto_filter.ref = f"A{header_row}:{last_letter}{last_row}"
    ws.print_title_rows = f"{header_row}:{header_row}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = 0.3
    ws.page_margins.right = 0.3
    ws.page_margins.top = 0.5
    ws.page_margins.bottom = 0.5

    build_help_sheet(wb, title)
    return wb


def build_help_sheet(wb, title):
    ws = wb.create_sheet("填写说明")
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 88

    ws["A1"] = title + " · 填写说明"
    ws["A1"].font = TITLE_FONT
    ws.merge_cells("A1:B1")
    ws.row_dimensions[1].height = 30

    rows = [
        ("这张表做什么", "把执行清单里还不能直接落地的事项集中列出来，由客户或业务负责人逐条拍板。"),
        ("应用名称", "事项所在的应用/模块，与客户系统菜单一致。"),
        ("表单名称", "事项所在的表单，写到子表或页签级别。"),
        ("需求来源", "这条需求是谁、在什么材料/会议/工单里提出的。"),
        ("业务场景", "谁在什么情况下做什么、现在哪里有问题、这次想调整什么。"),
        ("待明确问题", "需要客户明确回答的具体问题，一次只问一件事。"),
        ("建议方案", "清单生成方推荐的做法和理由；客户可以采纳，也可以另定。"),
        ("不确认的影响", "如果这条迟迟不定，会卡住哪些待办、造成什么后果。"),
        ("用户决策", "从下拉中选择：采纳建议 / 不采纳 / 改用其他方案 / 暂缓。"),
        ("决策备注", "写补充口径、选择其他方案的具体做法、暂缓原因或计划时间。"),
        ("填完之后", "回传本表，执行清单会按决策结果更新；未定的继续保留在待明确事项中。"),
    ]
    start = 3
    for idx, (label, text) in enumerate(rows, start=start):
        a = ws.cell(row=idx, column=1, value=label)
        b = ws.cell(row=idx, column=2, value=text)
        a.font = Font(name="Microsoft YaHei", size=10, bold=True, color="1F3864")
        a.fill = FILL_HEAD
        a.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        a.border = BORDER
        b.font = BODY_FONT
        b.alignment = WRAP_TOP
        b.border = BORDER
        ws.row_dimensions[idx].height = max(28, estimate_lines(text, 88) * 17 + 8)

    opt_row = start + len(rows) + 1
    ws.cell(row=opt_row, column=1, value="决策选项").font = Font(
        name="Microsoft YaHei", size=10, bold=True, color="1F3864"
    )
    for i, opt in enumerate(DECISION_OPTIONS):
        cell = ws.cell(row=opt_row + 1 + i, column=1, value=opt)
        cell.font = BODY_FONT
        cell.fill = FILL_DECISION
        cell.border = BORDER
        cell.alignment = Alignment(horizontal="left", vertical="center")
        hint = {
            "采纳建议": "按「建议方案」执行，执行清单直接采用该方案。",
            "不采纳": "不同意建议方案，请在决策备注里写清原因和替代口径。",
            "改用其他方案": "采用另一种做法，请在决策备注里写清具体做法。",
            "暂缓": "本期不做或稍后再定，请在决策备注里写清原因和计划时间。",
        }[opt]
        h = ws.cell(row=opt_row + 1 + i, column=2, value=hint)
        h.font = BODY_FONT
        h.alignment = WRAP_TOP
        h.border = BORDER


def main():
    parser = argparse.ArgumentParser(description="根据待明确事项 JSON 生成决策 Excel")
    parser.add_argument("input", help="待明确事项 JSON 文件")
    parser.add_argument("output", nargs="?", default="待明确事项决策表.xlsx", help="输出的 xlsx 文件")
    parser.add_argument("--title", default="待明确事项决策表", help="表头标题")
    args = parser.parse_args()

    rows = load_pending(args.input)
    if not rows:
        sys.exit("待明确事项为空，不需要生成决策 Excel。")

    wb = build_workbook(rows, args.title)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    print(f"已生成：{out}（{len(rows)} 条待明确事项）")


if __name__ == "__main__":
    main()
