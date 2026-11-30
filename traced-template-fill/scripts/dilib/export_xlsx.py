# -*- coding: utf-8 -*-
"""Export a filled DOCX to an XLSX workbook using only the standard library.

Each top-level Word table becomes its own worksheet (caption used as the name when
available), merged cells are preserved, and the body paragraphs are kept on a
"正文" sheet. Numbers are written as numbers; ranges and verdicts stay as text.
"""
from __future__ import annotations

import os
import re
from unicodedata import east_asian_width
import zipfile
from xml.sax.saxutils import escape, quoteattr

from . import fs
from .common import DIError
from .names import units
from .read_docx import DocxReader
from .read_other import col_letter

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,15})?\Z")
SHEET_BAD = re.compile(r"[\[\]:*?/\\]")


def _text(value):
    return INVALID.sub("", str(value or "")).replace("\r\n", "\n").replace("\r", "\n")[:32767]


def _sheet_name(value, used):
    base = SHEET_BAD.sub("_", _text(value).strip()).strip("'") or "表"
    base = _sheet_prefix(base, 31)
    name = base
    n = 2
    while name.casefold() in used:
        suffix = "~%d" % n
        name = _sheet_prefix(base, 31 - len(suffix)) + suffix
        n += 1
    used.add(name.casefold())
    return name


def _sheet_prefix(name, width):
    prefix = []
    for char in name:
        width -= units(char)
        if width < 0:
            break
        prefix.append(char)
    return "".join(prefix).rstrip("'")


def _cell(ref, value):
    text = _text(value)
    if text == "":
        return ""
    if NUMBER.fullmatch(text) and len(text.lstrip("-").replace(".", "").lstrip("0")) <= 15:
        return '<c r="%s"><v>%s</v></c>' % (ref, text)
    return '<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, escape(text))


def _sheet_xml(rows, merges):
    widths = {}
    for row in rows:
        for c, value in enumerate(row):
            text = _text(value)
            widest_line = max((sum(2 if east_asian_width(ch) in {"F", "W"} else 1 for ch in line)
                               for line in text.split("\n")), default=0)
            widths[c] = max(widths.get(c, 0), min(60, max(10, widest_line + 2)))
    out = [XML_HEAD, '<worksheet xmlns="%s">' % NS]
    if widths:
        out.append("<cols>")
        for c in sorted(widths):
            out.append('<col min="%d" max="%d" width="%d" customWidth="1"/>' % (c + 1, c + 1, widths[c]))
        out.append("</cols>")
    out.append("<sheetData>")
    for r, row in enumerate(rows, 1):
        cells = "".join(_cell("%s%d" % (col_letter(c), r), value) for c, value in enumerate(row))
        out.append('<row r="%d">%s</row>' % (r, cells))
    out.append("</sheetData>")
    if merges:
        out.append('<mergeCells count="%d">' % len(merges))
        out.extend('<mergeCell ref="%s"/>' % ref for ref in merges)
        out.append("</mergeCells>")
    out.append("</worksheet>")
    return "".join(out)


def _table_sheet(block):
    rows = [[""] * block["ncols"] for _ in range(block["nrows"])]
    merges = []
    for cell in block.get("cells", []):
        r, c = cell["r"], cell["c"]
        if r >= len(rows) or c >= len(rows[r]):
            continue
        rows[r][c] = cell.get("text", "")
        rs, cs = cell.get("rs", 1), cell.get("cs", 1)
        if rs > 1 or cs > 1:
            merges.append("%s%d:%s%d" % (col_letter(c), r + 1, col_letter(c + cs - 1), r + rs))
    return rows, merges


def docx_to_xlsx(src, dst):
    """Write an XLSX export of the final DOCX tables and body text."""
    if not fs.is_file(src):
        raise DIError("找不到要导出的终稿：%s" % src)
    model = DocxReader(src).read()
    top = [b for b in model.get("blocks", []) if "in" not in b]
    body = []
    tables = []
    for block in top:
        if block["t"] == "p":
            text = block.get("text", "").strip()
            if text:
                body.append([text])
        elif block["t"] == "tbl":
            tables.append(block)
            body.append(["[表%d]" % len(tables)])
    if not body and not tables:
        body = [["文档没有可导出的段落或表格"]]
    used = {"正文".casefold(), "history"}
    sheets = [("正文", body, [])]
    for index, block in enumerate(tables, 1):
        rows, merges = _table_sheet(block)
        cap = block.get("cap") or "表%d" % index
        sheets.append((_sheet_name(cap, used), rows, merges))

    out_dir = os.path.dirname(os.path.abspath(fs.plain(dst)))
    fs.makedirs(out_dir, exist_ok=True)
    tmp = str(dst) + ".tmp-%d" % os.getpid()
    overrides = "".join(
        '<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % i
        for i in range(1, len(sheets) + 1))
    content_types = (XML_HEAD + '<Types xmlns="%s">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     '%s<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                     '</Types>') % (CT, overrides)
    root_rels = (XML_HEAD + '<Relationships xmlns="%s"><Relationship Id="rId1" '
                 'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                 'Target="xl/workbook.xml"/></Relationships>') % PKG
    workbook_sheets = "".join(
        '<sheet name=%s sheetId="%d" r:id="rId%d"/>' % (quoteattr(name), i, i)
        for i, (name, _rows, _merges) in enumerate(sheets, 1))
    workbook = (XML_HEAD + '<workbook xmlns="%s" xmlns:r="%s"><sheets>%s</sheets></workbook>') % (
        NS, RNS, workbook_sheets)
    rels = "".join(
        '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet%d.xml"/>' % (i, i) for i in range(1, len(sheets) + 1))
    rels += ('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
             'Target="styles.xml"/>' % (len(sheets) + 1))
    workbook_rels = (XML_HEAD + '<Relationships xmlns="%s">%s</Relationships>') % (PKG, rels)
    styles = (XML_HEAD + '<styleSheet xmlns="%s">'
              '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border/></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
              '</styleSheet>') % NS
    try:
        with fs.zip_open(tmp, "w", zipfile.ZIP_DEFLATED) as book:
            book.writestr("[Content_Types].xml", content_types)
            book.writestr("_rels/.rels", root_rels)
            book.writestr("xl/workbook.xml", workbook)
            book.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
            book.writestr("xl/styles.xml", styles)
            for i, (_name, rows, merges) in enumerate(sheets, 1):
                book.writestr("xl/worksheets/sheet%d.xml" % i, _sheet_xml(rows, merges))
        fs.replace(tmp, dst)
    except OSError:
        try:
            fs.unlink(tmp, missing_ok=True)
        except OSError:
            pass
        raise
    return dst
