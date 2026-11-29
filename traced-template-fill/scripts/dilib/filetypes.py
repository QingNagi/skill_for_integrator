"""Formats accepted by readers and external Office converters."""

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
