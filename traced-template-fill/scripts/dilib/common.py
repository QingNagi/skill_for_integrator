# -*- coding: utf-8 -*-
"""通用工具：控制台输出、JSON读写、哈希、中文字号、文本归一化与相似度。"""
from __future__ import annotations

import codecs
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import uuid

from . import fs
from .engineering import bigrams, norm_text

TOOL_AUTHOR = "文档整合助手"      # 草稿批注作者名（定稿时据此删除）
TOOL_INITIALS = "AI"


# ---------------------------------------------------------------- 控制台
def setup_console():
    """输出编码：被管道读取（模型/脚本调用）时用 UTF-8；人在 cmd 窗口直接运行时沿用控制台编码。
    DI_UTF8=1 强制 UTF-8，DI_UTF8=0 强制控制台编码。"""
    force = os.environ.get("DI_UTF8")
    for stream in (sys.stdout, sys.stderr):
        try:
            tty = stream.isatty()
            if force == "1" or (force != "0" and not tty):
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                stream.reconfigure(errors="replace")
        except Exception:
            pass


def out(*parts):
    print(*parts, flush=True)


class DIError(Exception):
    """可预期的错误：只打印消息，不打印堆栈。"""


class ReviewBlocked(DIError):
    """The requested document needs a reviewer decision or corrected input."""


# ---------------------------------------------------------------- 文件
def read_json(path, default=None):
    if not fs.exists(path):
        return default
    with fs.open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(path, data, compact=False):
    directory = os.path.dirname(os.path.abspath(path))
    fs.makedirs(directory, exist_ok=True)
    tmp = os.path.join(directory, ".di-" + uuid.uuid4().hex + ".tmp")
    stream = fs.open(tmp, "x", encoding="utf-8")
    try:
        with stream:
            if compact:
                json.dump(data, stream, ensure_ascii=False, separators=(",", ":"))
            else:
                json.dump(data, stream, ensure_ascii=False, indent=1)
        # Windows readers may briefly hold the old file without delete sharing.
        for delay in (0.025, 0.05, 0.1, 0.2, 0.4, 0.8, None):
            try:
                fs.replace(tmp, path)
                break
            except OSError as exc:
                if delay is None or getattr(exc, "winerror", None) not in (5, 32, 33):
                    raise
                time.sleep(delay)
    except BaseException as original:
        try:
            fs.unlink(tmp)
        except OSError as cleanup_error:
            raise original from cleanup_error
        raise


# ---------------------------------------------------------------- 文本解码
# Bump when decode_text can return different text for the same bytes. Parsed
# models of text sources (csv/tsv/txt/md) carry this number in their cache entry.
TEXT_DECODER_VERSION = 2

_BOMS = (  # UTF-32 LE starts with the UTF-16 LE BOM, so the longer marks come first.
    (b"\xff\xfe\x00\x00", "utf-32-le", "UTF-32 LE"),
    (b"\x00\x00\xfe\xff", "utf-32-be", "UTF-32 BE"),
    (b"\xef\xbb\xbf", "utf-8-sig", "UTF-8"),
    (b"\xff\xfe", "utf-16-le", "UTF-16 LE"),
    (b"\xfe\xff", "utf-16-be", "UTF-16 BE"),
)
_LABELS = {"utf-8": "UTF-8", "utf-8-sig": "UTF-8", "gb18030": "GB18030", "latin-1": "Latin-1",
           "utf-16-le": "UTF-16 LE", "utf-16-be": "UTF-16 BE", "utf-32-le": "UTF-32 LE", "utf-32-be": "UTF-32 BE"}


class DecodedText(tuple):
    """(text, encoding, bom, warnings) with a readable label for reports."""
    __slots__ = ()

    def __new__(cls, text, encoding, bom=False, warnings=()):
        return tuple.__new__(cls, (text, encoding, bom, list(warnings)))

    text = property(lambda self: self[0])
    encoding = property(lambda self: self[1])
    bom = property(lambda self: self[2])
    warnings = property(lambda self: self[3])

    @property
    def label(self):
        name = _LABELS.get(self.encoding, self.encoding)
        return name + ("（带 BOM）" if self.bom else "")


def _utf32_layout(sample, order):
    """Reject layouts outside Unicode planes before trying the strict decoder."""
    high, plane = (3, 2) if order == "le" else (0, 1)
    return not any(sample[high::4]) and max(sample[plane::4]) <= 0x10


def _text_score(text):
    """Prefer printable text, then the ASCII/CJK repertoire of supported exports."""
    if not text:
        return 0.0, 0.0
    bad = common = 0
    for ch in text:
        code = ord(ch)
        control = ch not in "\t\n\r\f" and (code < 0x20 or 0x7f <= code < 0xa0)
        if control or unicodedata.category(ch) in ("Cn", "Co", "Cs"):
            bad += 1
        elif code < 0x7f or 0x4e00 <= code <= 0x9fff or 0x3000 <= code <= 0x303f or 0xff00 <= code <= 0xffef:
            common += 1
    return 1 - bad / len(text), common / len(text)


def _guess_wide(raw):
    """Score aligned BOM-less UTF-16/32 candidates against the text in the sample."""
    sample = raw[:65536]
    zeros = sample.count(0)
    if not zeros or len(raw) % 2:
        return None
    final = len(sample) == len(raw)
    candidates = []
    if len(raw) % 4 == 0:
        for order in ("le", "be"):
            if _utf32_layout(sample, order):
                candidates.append("utf-32-" + order)
    if not candidates and len(sample) > 2 and (zeros == 1 or zeros * 4 < len(sample)):
        # Sparse NULs in otherwise ordinary UTF-8 can produce printable but
        # unrelated UTF-16 characters. Keep these NULs for text argument validation.
        try:
            plain = codecs.getincrementaldecoder("utf-8")().decode(sample, final=final)
            if _text_score(plain.replace("\x00", ""))[0] == 1.0:
                return None
        except UnicodeDecodeError:
            pass
    candidates.extend(("utf-16-le", "utf-16-be"))
    best, score = None, (0.0, 0.0)
    for enc in candidates:
        try:
            # The 64 KiB boundary can split a surrogate pair.
            text = codecs.getincrementaldecoder(enc)().decode(sample, final=final)
        except UnicodeDecodeError:
            continue
        value = _text_score(text)
        if value > score:
            best, score = enc, value
    return best if score[0] >= 0.95 else None


def decode_text(raw, strict=False, what="文本"):
    """Decode exported text: BOM, BOM-less UTF-16/32, UTF-8, GB18030, then Latin-1 (lenient only).

    Returns DecodedText(text, encoding, bom, warnings). strict=True raises DIError instead of
    falling back to Latin-1 and instead of replacing a truncated final UTF-8 character."""
    if isinstance(raw, str):
        return DecodedText(raw, "utf-8")
    raw = bytes(raw)
    for mark, encoding, _ in _BOMS:
        if raw.startswith(mark):
            try:
                # "utf-8-sig" removes exactly one BOM, as 1.4.0 did; the encoding name stays compatible.
                text = raw.decode(encoding) if encoding == "utf-8-sig" else raw[len(mark):].decode(encoding)
                return DecodedText(text, encoding, True)
            except UnicodeDecodeError:
                if encoding.startswith("utf-32"):
                    continue      # FF FE 00 00 may also be a UTF-16 LE BOM followed by U+0000.
                break
    wide = _guess_wide(raw)
    if wide:
        try:
            return DecodedText(raw.decode(wide), wide)
        except UnicodeDecodeError:
            pass
    try:
        return DecodedText(raw.decode("utf-8"), "utf-8")
    except UnicodeDecodeError as exc:
        truncated = exc.reason == "unexpected end of data" and exc.end == len(raw) and len(raw) - exc.start < 4
        if truncated and not strict:
            return DecodedText(raw.decode("utf-8", "replace"), "utf-8", False,
                               ["%s末尾的字符不完整（文件可能被截断），已按 UTF-8 读取并以替换符表示" % what])
        if truncated:
            raise DIError("%s末尾的 UTF-8 字符不完整，文件可能被截断。" % what)
    try:
        return DecodedText(raw.decode("gb18030"), "gb18030")
    except UnicodeDecodeError:
        pass
    if strict:
        raise DIError("%s编码须为 UTF-8、UTF-16、UTF-32 或 GB18030（GBK）。" % what)
    return DecodedText(raw.decode("latin-1"), "latin-1", False,
                       ["%s不是 UTF-8、UTF-16、UTF-32 或 GB18030，已按 Latin-1 读取，中文和符号可能显示为乱码，请核对原件或另存为 UTF-8" % what])


def normalize_quote(text):
    """Recorded user wording: LF line endings, no trailing newline, every other character kept."""
    return text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


def cache_hasher():
    """Keep cache keys and saved answers compatible with previous releases."""
    return hashlib.new("sha1", usedforsecurity=False)


extended_path = fs.storage


def file_sha1(path, n=16):
    h = cache_hasher()
    with fs.open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:n]


def ensure_dir(p):
    fs.makedirs(p, exist_ok=True)
    return p


def contains_model_code(text, code):
    """Match a whole product code, including its revision suffix, alongside Chinese text."""
    if not code:
        return False
    return bool(re.search(r'(?<![a-z0-9-])' + re.escape(code) + r'(?![a-z0-9]|-[a-z0-9])',
                          text or '', flags=re.IGNORECASE | re.ASCII))


def lock_file_of(path):
    """Word/WPS 打开文件时产生的 ~$ 锁文件路径（存在说明文件正被编辑）。"""
    d, b = os.path.split(path)
    cands = ["~$" + b[2:], "~$" + b[1:], "~$" + b] if len(b) > 2 else ["~$" + b]
    for c in cands:
        p = os.path.join(d, c)
        if fs.exists(p):
            return p
    return None


# ---------------------------------------------------------------- 中文字号
CN_SIZES = {
    "初号": 42, "小初": 36, "一号": 26, "小一": 24, "二号": 22, "小二": 18,
    "三号": 16, "小三": 15, "四号": 14, "小四": 12, "五号": 10.5, "小五": 9,
    "六号": 7.5, "小六": 6.5, "七号": 5.5, "八号": 5,
}


def parse_size(v):
    """'小四' / '12' / '12pt' / '10.5磅' -> 磅值(float)。"""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s in CN_SIZES:
        return float(CN_SIZES[s])
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(pt|磅|号)?$", s, re.I)
    if m:
        return float(m.group(1))
    raise DIError("无法识别的字号：%s" % v)


# ---------------------------------------------------------------- 文本
def token_scores(query, candidate):
    """Return query coverage and similarity using one intersection."""
    shared = len(query & candidate)
    if not shared:
        return 0.0, 0.0
    union_size = len(query) + len(candidate) - shared
    similarity = shared / min(len(query), len(candidate)) * 0.7 + shared / union_size * 0.3
    return shared / len(query), similarity


def sim(a, b):
    """基于二元组的相似度（0~1），对中文短语足够稳健且无需分词库。"""
    return token_scores(bigrams(a), bigrams(b))[1]


def contains_score(query, text):
    """query 的 token 在 text 中出现的比例。"""
    Q = bigrams(query)
    if not Q:
        return 0.0
    T = bigrams(text)
    return len(Q & T) / len(Q)


def short(s, n=60):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def runs_text(runs):
    return "".join(r[0] for r in runs)


# ---------------------------------------------------------------- 数字格式
_NUM_RE = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


_NUMERIC_GLYPHS = str.maketrans("−－–＋～µ", "---+~μ")


def numeric_text(value):
    """Normalize measurement notation while preserving unit case and source text."""
    return str(value).strip().translate(_NUMERIC_GLYPHS)


def to_number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if v is None:
        return None
    s = numeric_text(v).replace("，", ",")
    if _NUM_RE.match(s):
        return float(s)
    return None


def fmt_number(x, decimals=2, min_sig=3, max_decimals=6, strip_zeros=True):
    """默认规则：保留 decimals 位小数，但至少保证 min_sig 位有效数字；去掉末尾 0。
    例：107.347968->107.35, -0.888689->-0.889, 0.004105->0.00411, 40.0->40"""
    if x is None:
        return ""
    if x == 0:
        return "0"
    import math
    ax = abs(x)
    d = decimals
    if min_sig:
        mag = int(math.floor(math.log10(ax)))          # 最高位数量级
        need = min_sig - 1 - mag                         # 达到 min_sig 位有效数字需要的小数位
        d = max(d, need)
    d = max(0, min(d, max_decimals))
    s = ("%." + str(d) + "f") % x
    if strip_zeros and "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", "+0"):
        s = "0"
    return s
