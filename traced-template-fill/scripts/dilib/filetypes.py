"""Formats accepted by readers and external Office converters."""
from __future__ import annotations

import os
import re

from .common import DIError

# Extension groups record the reader, conversion family and discovery scope.
READERS = {
    "word": (".docx", ".docm", ".dotx"),
    "word_conversion": (".doc", ".wps", ".wpt", ".rtf", ".dot", ".odt", ".mht"),
    "sheet": (".xlsx", ".xlsm"),
    "sheet_conversion": (".xls", ".et", ".ett", ".ods", ".xlsb"),
    "text": (".csv", ".tsv", ".md", ".markdown", ".txt"),
    "pdf": (".pdf",),
    "word_convert_only": (".html", ".htm"),
    "metafile": (".emf", ".wmf"),
}

DOC_EXT = frozenset(READERS["word"])
LEGACY_WORD = frozenset(READERS["word_conversion"])
SHEET_EXT = frozenset(READERS["sheet"])
LEGACY_SHEET = frozenset(READERS["sheet_conversion"])
TEXT_EXT = frozenset(READERS["text"])
WORD_INPUT = DOC_EXT | LEGACY_WORD | frozenset(READERS["word_convert_only"])
EXCEL_INPUT = SHEET_EXT | LEGACY_SHEET
DOC_TYPES = DOC_EXT | LEGACY_WORD | EXCEL_INPUT | TEXT_EXT | frozenset(READERS["pdf"])
METAFILE_EXT = frozenset(READERS["metafile"])

FINAL_FORMATS = ("docx", "doc", "pdf", "rtf", "md", "xlsx")
FORMAT_ALIASES = {"word": "docx", "markdown": "md", "excel": "xlsx", "sheet": "xlsx"}


def final_formats(value):
    """Normalize a CLI string or saved list, retaining unsupported requests for reporting."""
    if value is None:
        return []
    entries = value.split(",") if isinstance(value, str) else value
    if not isinstance(entries, (tuple, list)) or not all(isinstance(item, str) for item in entries):
        raise DIError("终稿格式须为逗号分隔的文本或格式名称列表。")
    formats = (FORMAT_ALIASES.get(item.strip().lower().lstrip("."), item.strip().lower().lstrip("."))
               for item in entries)
    return list(dict.fromkeys(fmt for fmt in formats if fmt))


def original_final(target):
    """The editable format closest to the template the user supplied."""
    ext = os.path.splitext(str(target or ""))[1].lower()
    if ext in (".doc", ".dot", ".wps", ".wpt"):
        return "doc"
    if ext == ".rtf":
        return "rtf"
    return "docx"


def requested_final_formats(task):
    """Formats the user explicitly asked to receive, read from the request text.

    Only phrases with an output verb count, so “源文件是 PDF/Excel” does not change delivery.
    """
    text = task or ""
    found = []
    def asked(words):
        return re.search(r"(?:输出|导出|生成|另存|交付|发给|给我|保存为)[^。；;\n]{0,24}(?:%s)" % words,
                         text, re.I)
    if asked(r"markdown|\.md|(?<![a-z])md(?![a-z])"):
        found.append("md")
    if asked(r"(?<![a-z])pdf(?![a-z])"):
        found.append("pdf")
    if asked(r"excel|xlsx|电子表格"):
        found.append("xlsx")
    if re.search(r"(?:保持|沿用|与|同)[^。；;\n]{0,10}(?:模板|原文件|原文档)[^。；;\n]{0,10}(?:格式|扩展名)|原(?:模板|文件|文档)?格式", text):
        found.append("original")
    return list(dict.fromkeys(found))
