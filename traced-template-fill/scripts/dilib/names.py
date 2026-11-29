"""Portable names for generated artifacts, including compound suffixes."""
from collections import Counter
import hashlib
import os
import re


_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
    *("COM" + n for n in "123456789¹²³"), *("LPT" + n for n in "123456789¹²³"),
}
_UNSAFE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')


def units(value):
    return len(os.fsdecode(value).encode("utf-16-le", "surrogatepass")) // 2


def _bytes(value):
    return len(value.encode("utf-8", "surrogatepass"))


def fit_name(stem, suffix="", *, max_units=200, max_bytes=240):
    """Keep the complete known suffix and add a stable tag if the stem needs shortening."""
    original = str(stem)
    stem = _UNSAFE.sub("_", original).strip(" .") or "unnamed"
    if stem.split(".", 1)[0].rstrip().upper() in _WINDOWS_RESERVED:
        stem = "_" + stem
    result = stem + suffix
    if units(result) <= max_units and _bytes(result) <= max_bytes:
        return result
    tag = "~" + hashlib.sha256(original.encode("utf-8", "surrogatepass")).hexdigest()[:8] + suffix
    left_units, left_bytes = max_units - units(tag), max_bytes - _bytes(tag)
    if left_units < 0 or left_bytes < 0:
        raise ValueError("生成文件名的固定后缀过长")
    end = 0
    for character in stem:
        left_units -= units(character)
        left_bytes -= _bytes(character)
        if min(left_units, left_bytes) < 0:
            break
        end += 1
    return stem[:end].rstrip(" .") + tag


def artifact_stem(value):
    # Space for a versioned draft suffix, Office's owner file, and local temporary names.
    return fit_name(value, max_units=176, max_bytes=208)


def final_name(stem, extension):
    return fit_name(stem, "_终稿." + extension)


def snapshot_names(entries):
    candidates = {}
    for alias, original, work in entries:
        stem, ext = os.path.splitext(os.path.basename(original))
        converted = os.path.splitext(work)[1].lower()
        if converted in (".docx", ".xlsx") and converted != ext.lower():
            ext = converted
        candidates[alias] = (stem, ext, fit_name(stem, ext))

    counts = Counter(value[2].casefold() for value in candidates.values())
    reserved = set(counts)
    names = {}
    for alias, (stem, ext, base) in candidates.items():
        if counts[base.casefold()] > 1:
            base = fit_name(alias + "_" + stem, ext)
            version = 1
            while base.casefold() in reserved:
                version += 1
                base = fit_name(alias + "_" * version + stem, ext)
        names[alias] = base
        reserved.add(base.casefold())
    return names
