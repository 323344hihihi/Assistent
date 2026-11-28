"""最小的 .xlsx 读写，只用标准库。

为什么自己写：课表导出、Excel 课表导入不想为此强制大家装 openpyxl。

能做的：
  write_xlsx(path, [(表名, Sheet), ...])
      文字、数字、合并单元格、列宽、行高、冻结窗格，几种内置样式。
  read_workbook(路径或字节串)
      每个工作表的单元格文字和合并区域（带坐标），给课表识别用。

不能做的：公式、日期格式、图表。日期在 Excel 里存的是数字，读出来就是数字。
"""
import io
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

_NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"

_HEADER = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def _local(tag):
    """去掉命名空间，'{ns}c' 变成 'c'。"""
    return tag.rsplit("}", 1)[-1]


class Sheet:
    """一张工作表。行列都是 0 起点的下标。

    样式只有这几种：
      plain  无边框
      title  大号加粗居中，无边框
      header 加粗、浅蓝底、边框、居中
      label  浅灰底、边框、居中
      body   边框、居中、自动换行
      left   边框、靠左上、自动换行
    """

    STYLES = ("plain", "title", "header", "label", "body", "left")

    def __init__(self):
        self.cells = {}          # (r, c) -> (值, 样式名)
        self.merges = []         # [(r1, c1, r2, c2)]，含两端
        self.widths = {}         # 列 -> 宽度
        self.heights = {}        # 行 -> 高度（多次设置取最大）
        self.freeze = None       # (冻结几行, 冻结几列)

    def set(self, r, c, value, style="body"):
        """写一个格子。value 是文字或数字。"""
        if style not in self.STYLES:
            raise ValueError("未知样式：%s" % style)
        self.cells[(int(r), int(c))] = (value, style)

    def merge(self, r1, c1, r2, c2):
        """合并一个矩形区域。只有左上角的格子会有内容，其余格子的内容会被遮住。"""
        self.merges.append((int(r1), int(c1), int(r2), int(c2)))

    def col_width(self, c, width):
        self.widths[int(c)] = float(width)

    def row_height(self, r, height):
        r = int(r)
        self.heights[r] = max(self.heights.get(r, 0.0), float(height))

    def freeze_panes(self, rows, cols):
        """冻结左上角几行几列。"""
        self.freeze = (int(rows), int(cols))

    def bounds(self):
        """(最大行, 最大列)，空表返回 (-1, -1)。"""
        if not self.cells and not self.merges:
            return -1, -1
        rs = [r for r, _ in self.cells] + [m[0] for m in self.merges] + [m[2] for m in self.merges]
        cs = [c for _, c in self.cells] + [m[1] for m in self.merges] + [m[3] for m in self.merges]
        return max(rs), max(cs)


def col_letter(c):
    """0 -> A，26 -> AA。"""
    s = ""
    c = int(c) + 1
    while c:
        c, rem = divmod(c - 1, 26)
        s = chr(ord("A") + rem) + s
    return s


def ref(r, c):
    return "%s%d" % (col_letter(c), int(r) + 1)


def write_xlsx(path, sheets):
    """把 [(表名, Sheet), ...] 写成 .xlsx 文件，返回路径字符串。"""
    shared, shared_index = [], {}

    def sid(text):
        if text not in shared_index:
            shared_index[text] = len(shared)
            shared.append(text)
        return shared_index[text]

    def cell_xml(r, c, value, style):
        s = Sheet.STYLES.index(style)
        if isinstance(value, bool):
            value = str(value)
        if isinstance(value, (int, float)):
            return '<c r="%s" s="%d"><v>%s</v></c>' % (ref(r, c), s, repr(value) if isinstance(value, float) else value)
        text = "" if value is None else str(value)
        return '<c r="%s" s="%d" t="s"><v>%d</v></c>' % (ref(r, c), s, sid(text))

    files = {
        "[Content_Types].xml": _HEADER + (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
            '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
            '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
            + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" '
                      'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1)
                      for i in range(len(sheets)))
            + "</Types>"),
        "_rels/.rels": _HEADER + (
            '<Relationships xmlns="%s">'
            '<Relationship Id="rId1" Type="%s/officeDocument" Target="xl/workbook.xml"/>'
            '<Relationship Id="rId2" Type="%s/metadata/core-properties" Target="docProps/core.xml"/>'
            '<Relationship Id="rId3" Type="%s/extended-properties" Target="docProps/app.xml"/>'
            "</Relationships>" % (_NS_PKG_REL, _NS_PKG_REL, _NS_PKG_REL, _NS_PKG_REL)),
        "docProps/core.xml": _HEADER + (
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:creator>Assistent</dc:creator></cp:coreProperties>'),
        "docProps/app.xml": _HEADER + (
            '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
            "<Application>Assistent</Application></Properties>"),
        "xl/styles.xml": _HEADER + _STYLES_XML,
        "xl/workbook.xml": _HEADER + (
            '<workbook xmlns="%s" xmlns:r="%s"><sheets>%s</sheets></workbook>'
            % (_NS_MAIN, _NS_REL, "".join(
                '<sheet name="%s" sheetId="%d" r:id="rId%d"/>'
                % (escape(_safe_sheet_name(name)), i + 1, i + 1)
                for i, (name, _) in enumerate(sheets)))),
        "xl/_rels/workbook.xml.rels": _HEADER + (
            '<Relationships xmlns="%s">%s'
            '<Relationship Id="rId%d" Type="%s/styles" Target="styles.xml"/>'
            '<Relationship Id="rId%d" Type="%s/sharedStrings" Target="sharedStrings.xml"/>'
            "</Relationships>" % (_NS_PKG_REL, "".join(
                '<Relationship Id="rId%d" Type="%s/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, _NS_REL, i + 1)
                for i in range(len(sheets))), len(sheets) + 1, _NS_REL, len(sheets) + 2, _NS_REL)),
    }
    for i, (_, sheet) in enumerate(sheets):
        files["xl/worksheets/sheet%d.xml" % (i + 1)] = _HEADER + _sheet_xml(sheet, cell_xml)
    files["xl/sharedStrings.xml"] = _HEADER + (
        '<sst xmlns="%s" count="%d" uniqueCount="%d">%s</sst>'
        % (_NS_MAIN, len(shared), len(shared),
           "".join("<si><t>%s</t></si>" % escape(t) for t in shared)))

    out_path = str(path) if isinstance(path, (str, os.PathLike)) else path
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:   # path 也可以是 BytesIO 这类文件对象
        for name, xml in files.items():
            zf.writestr(name, xml.encode("utf-8"))
    return out_path


def _safe_sheet_name(name):
    name = re.sub(r"[\[\]:*?/\\]", " ", str(name)).strip() or "Sheet1"
    return name[:31]


_STYLES_XML = (
    '<styleSheet xmlns="%s">'
    '<fonts count="3">'
    '<font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="14"/><name val="Calibri"/></font>'
    "</fonts>"
    '<fills count="4">'
    '<fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFDDEBF7"/><bgColor indexed="64"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFF2F2F2"/><bgColor indexed="64"/></patternFill></fill>'
    "</fills>"
    '<borders count="2">'
    "<border><left/><right/><top/><bottom/><diagonal/></border>"
    '<border>'
    '<left style="thin"><color rgb="FF7F7F7F"/></left>'
    '<right style="thin"><color rgb="FF7F7F7F"/></right>'
    '<top style="thin"><color rgb="FF7F7F7F"/></top>'
    '<bottom style="thin"><color rgb="FF7F7F7F"/></bottom>'
    "<diagonal/></border>"
    "</borders>"
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    # 顺序和 Sheet.STYLES 一一对应：plain, title, header, label, body, left
    '<cellXfs count="6">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
    '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
    '<xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="top" wrapText="1"/></xf>'
    "</cellXfs>"
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    "</styleSheet>") % _NS_MAIN


def _sheet_xml(sheet, cell_xml):
    max_r, max_c = sheet.bounds()
    parts = ['<worksheet xmlns="%s" xmlns:r="%s">' % (_NS_MAIN, _NS_REL)]
    if max_r >= 0:
        parts.append('<dimension ref="A1:%s"/>' % ref(max_r, max_c))

    parts.append('<sheetViews><sheetView workbookViewId="0">')
    if sheet.freeze and (sheet.freeze[0] or sheet.freeze[1]):
        rows, cols = sheet.freeze
        parts.append('<pane ySplit="%d" xSplit="%d" topLeftCell="%s" activePane="%s" state="frozen"/>'
                     % (rows, cols, ref(rows, cols),
                        "bottomRight" if rows and cols else ("bottomLeft" if rows else "topRight")))
    parts.append("</sheetView></sheetViews>")
    parts.append('<sheetFormatPr defaultRowHeight="16"/>')

    if sheet.widths:
        parts.append("<cols>%s</cols>" % "".join(
            '<col min="%d" max="%d" width="%.2f" customWidth="1"/>' % (c + 1, c + 1, w)
            for c, w in sorted(sheet.widths.items())))

    rows = {}
    for (r, c), (value, style) in sorted(sheet.cells.items()):
        rows.setdefault(r, []).append(cell_xml(r, c, value, style))
    parts.append("<sheetData>")
    for r in sorted(set(rows) | set(sheet.heights)):
        attrs = ' r="%d"' % (r + 1)
        if r in sheet.heights:
            attrs += ' ht="%.2f" customHeight="1"' % sheet.heights[r]
        parts.append("<row%s>%s</row>" % (attrs, "".join(rows.get(r, []))))
    parts.append("</sheetData>")

    if sheet.merges:
        parts.append('<mergeCells count="%d">%s</mergeCells>' % (
            len(sheet.merges), "".join(
                '<mergeCell ref="%s:%s"/>' % (ref(r1, c1), ref(r2, c2)) for r1, c1, r2, c2 in sheet.merges)))
    parts.append("</worksheet>")
    return "".join(parts)


# ---------------- 读 ----------------

def read_workbook(source):
    """读一个 .xlsx。source 是文件路径、字节串或已打开的二进制文件对象（如 BytesIO）。
    返回 [{name, cells, max_row, max_col}]；cells 每项是
    {r, c, r2, c2, text}：单元格左上角 (r, c) 和右下角 (r2, c2)，含两端、0 起点。
    被合并掉的从属单元格不单独返回。"""
    if isinstance(source, (str, os.PathLike)):
        with open(source, "rb") as f:
            source = f.read()
    elif not isinstance(source, (bytes, bytearray)):
        source = source.read()
    with zipfile.ZipFile(io.BytesIO(bytes(source))) as zf:
        names = set(zf.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in _iter_local(root, "si"):
                shared.append("".join(t.text or "" for t in _iter_local(si, "t")))
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for rel in _iter_local(ET.fromstring(zf.read("xl/_rels/workbook.xml.rels")), "Relationship"):
                target = rel.get("Target", "")
                rels[rel.get("Id")] = target.lstrip("/") if target.startswith("/") else "xl/" + target

        out = []
        for sh in _iter_local(ET.fromstring(zf.read("xl/workbook.xml")), "sheet"):
            target = rels.get(sh.get("{%s}id" % _NS_REL))
            if not target or target not in names:
                continue
            out.append(_parse_sheet(sh.get("name") or "Sheet", ET.fromstring(zf.read(target)), shared))
        return out


def _iter_local(root, name):
    for el in root.iter():
        if _local(el.tag) == name:
            yield el


def _split_ref(cell_ref):
    m = re.match(r"([A-Za-z]+)(\d+)", cell_ref or "")
    if not m:
        return None, None
    c = 0
    for ch in m.group(1).upper():
        c = c * 26 + (ord(ch) - ord("A") + 1)
    return int(m.group(2)) - 1, c - 1


def _parse_sheet(name, root, shared):
    cells = {}
    for c in _iter_local(root, "c"):
        pos = _split_ref(c.get("r", ""))
        if not pos or pos[0] is None:
            continue
        r, col = pos
        text = _cell_text(c, shared)
        if text != "":
            cells[(r, col)] = text
    for m in _iter_local(root, "mergeCell"):
        span = (m.get("ref") or "").split(":")
        first, last = _split_ref(span[0]), _split_ref(span[-1])
        if None in first or None in last:
            continue
        (r, col), text = first, cells.get(first, "")
        for rr in range(first[0], last[0] + 1):
            for cc in range(first[1], last[1] + 1):
                cells.pop((rr, cc), None)
        if text:
            cells[(r, col)] = (text, (last[0], last[1]))
    out, max_r, max_c = [], -1, -1
    for (r, c), v in sorted(cells.items()):
        text, end = (v if isinstance(v, tuple) else (v, (r, c)))
        out.append({"r": r, "c": c, "r2": end[0], "c2": end[1], "text": text})
        max_r, max_c = max(max_r, end[0]), max(max_c, end[1])
    return {"name": name, "cells": out, "max_row": max_r + 1, "max_col": max_c + 1}


def _cell_text(c, shared):
    """一个 <c> 元素的文字。"""
    t = c.get("t")
    if t == "inlineStr":
        return "".join(x.text or "" for x in _iter_local(c, "t"))
    v = next(_iter_local(c, "v"), None)
    if v is None or v.text is None:
        return ""
    if t == "s":
        try:
            return shared[int(v.text)]
        except (ValueError, IndexError):
            return ""
    if t == "b":
        return "TRUE" if v.text.strip() == "1" else "FALSE"
    if t in ("str", "e"):
        return v.text
    try:
        num = float(v.text)
    except ValueError:
        return v.text
    return str(int(num)) if num == int(num) and abs(num) < 1e15 else repr(num).rstrip("0").rstrip(".")
