"""Excel / CSV 课表：直接读单元格，不用 OCR。

读到的每个单元格带上行列位置，交给 recognize/layout.py 推断星期几和第几节。
合并单元格按合并后的范围算，所以"连着两节的课"能直接看出来。
"""
import csv
import io

from core import xlsx_io
from . import layout
from .common import RecognizeError

# 行列号换算成"坐标"用的单位。列宽和行高都当成一样，表头和内容用的是同一套坐标，
# 所以推断结果不受真实列宽影响。
COL_W, ROW_H = 1024.0, 256.0


def items_from_cells(cells):
    """[{r, c, r2, c2, text}] -> layout 要的 items。"""
    items = []
    for cell in cells:
        items.append({"text": str(cell.get("text") or ""),
                     "x0": cell["c"] * COL_W, "x1": (cell["c2"] + 1) * COL_W,
                     "y0": cell["r"] * ROW_H, "y1": (cell["r2"] + 1) * ROW_H})
    return items


def from_xlsx(data, source="xlsx"):
    """一个 .xlsx 的字节串 -> 推断结果。每个工作表都试一遍，取读出课最多的那个。"""
    try:
        sheets = xlsx_io.read_workbook(data)
    except Exception as e:
        raise RecognizeError("这个 Excel 读不了（只支持 .xlsx，老的 .xls 请在 Excel 里另存为 .xlsx）：%s" % e)
    if not sheets:
        raise RecognizeError("这个 Excel 里没有工作表。")
    results = []
    for sheet in sheets:
        res = layout.infer(items_from_cells(sheet["cells"]), source)
        res["sheet"] = sheet["name"]
        results.append(res)
    return _best(results, "没有从 Excel 里读出课表")


def from_csv(data, source="csv"):
    """CSV 的字节串 -> 推断结果。"""
    text = _decode(data)
    rows = _split_rows(text)
    cells = []
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            if value and value.strip():
                cells.append({"r": r, "c": c, "r2": r, "c2": c, "text": value.strip()})
    if not cells:
        raise RecognizeError("这个 CSV 是空的。")
    return _best([layout.infer(items_from_cells(cells), source)], "没有从 CSV 里读出课表")


def _best(results, empty_message):
    best = max(results, key=lambda r: len(r["records"]))
    if not best["records"]:
        reasons = []
        for i, r in enumerate(results):
            if len(results) > 1:
                reasons.append("第 %d 张表：%s" % (i + 1, "；".join(r["warnings"])))
            else:
                reasons.extend(r["warnings"])
        raise RecognizeError(empty_message + "。" + "；".join(dict.fromkeys(reasons)))
    return best


def _decode(data):
    for enc in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _split_rows(text):
    """按最像的分隔符切成二维表：制表符、分号、逗号里哪个多就用哪个。"""
    first = text.splitlines()[0] if text.splitlines() else ""
    delim = max((",", ";", "\t"), key=first.count)
    if first.count(delim) == 0:
        raise RecognizeError("CSV 第一行里没有逗号、分号或制表符，不知道列怎么分。")
    return [row for row in csv.reader(io.StringIO(text), delimiter=delim) if any(v.strip() for v in row)]
