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
_OUTPUT_VERB = re.compile(r"输出|导出|生成|另存(?:为)?|交付|发给|给我|保存为")
_NEGATION = re.compile(r"不需要|不要|不用|不必|无需|免于|禁止|(?<!分)别")
_ORIGINAL = re.compile(r"(?:保持|沿用|与|同)[^，,。；;\n]{0,10}(?:模板|原文件|原文档)[^，,。；;\n]{0,10}(?:格式|扩展名)|原(?:模板|文件|文档)?格式")
_FORMAT_MENTION = re.compile(
    r"(?<![a-z0-9_])\.?(" + "|".join((*FINAL_FORMATS, *FORMAT_ALIASES)) + r")(?![a-z0-9_])|电子表格",
    re.I,
)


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
    """Recognize brief positive output requests in a task with no explicit --format."""
    found = []
    for sentence in re.split(r"[。；;！？!\n]", task or ""):
        continuation = False
        for clause in re.split(r"[，,]", sentence):
            positive = _NEGATION.split(clause, maxsplit=1)[0]
            verb = _OUTPUT_VERB.search(positive)
            candidate = positive[verb.end():verb.end() + 40] if verb else positive
            candidate = re.sub(r"\bword\s*[（(]\s*\.?(docx?|rtf)\s*[）)]", r"\1", candidate, flags=re.I)
            matches = list(_FORMAT_MENTION.finditer(candidate))
            # A comma can continue a format list, but cannot make a source description
            # such as “Excel 作为来源” part of the output request.
            tail = _FORMAT_MENTION.sub("", candidate)
            format_only = bool(matches) and not re.sub(r"[\s、/和及与+＋]", "", tail)
            formats = []
            if verb or (continuation and format_only):
                for match in matches:
                    name = (match.group(1) or "xlsx").lower()
                    formats.append((match.start(), FORMAT_ALIASES.get(name, name)))
            original = _ORIGINAL.search(candidate)
            if original:
                formats.append((original.start(), "original"))
            found.extend(fmt for _, fmt in sorted(formats))
            continuation = bool(formats) and positive == clause
    return list(dict.fromkeys(found))
