# -*- coding: utf-8 -*-
"""表格列语义识别与“源表 -> 目标填写区”的列映射、行数据抽取。"""
from __future__ import annotations

import re

from .common import norm_text
from .read_other import col_index, col_letter

SHEET_TABLE_RE = re.compile(r"^X\d+$")
HEADER_FIELDS = ("cond", "min", "max", "unit", "limit", "typ", "method")
ROLE_SCORE = {"name": 6, "symbol": 5, "cond": 4, "min": 2, "max": 2, "unit": 2, "limit": 2, "typ": 1, "method": 1}

ROLE_WORDS = [
    ("symbol", ["参数符号", "符号", "代号", "symbol"]),
    ("cond", ["测试条件", "试验条件", "条件", "condition", "conditions"]),
    ("min", ["最小值", "最小", "下限", "min", "minimum", "lsl"]),
    ("max", ["最大值", "最大", "上限", "max", "maximum", "usl"]),
    ("typ", ["典型值", "典型", "typ", "typical"]),
    ("unit", ["单位", "unit", "units"]),
    ("method", ["测试方法", "试验方法", "方法", "method"]),
    ("group", ["a组分组", "分组", "组别", "subgroup"]),
    ("measured", ["实测值", "测试结果", "测量值", "测试值", "实测", "结果", "measured", "result"]),
    ("device", ["仪器名称及型号", "仪器名称", "设备编号", "设备名称", "有效期限", "有效期", "校准"]),
    ("remark", ["备注", "说明", "remark", "note"]),
    ("name", ["参数名称", "测试参数", "测试项目", "检验项目", "试验项目", "指标名称", "参数", "特性", "项目", "名称",
              "parameter", "characteristic", "item"]),
    ("limit", ["极值", "极限值", "规范值", "限值", "指标", "limits", "limit"]),
]
SAMPLE_RE = re.compile(r"^(#?\s*(\d+)\s*#|样品\s*(\d+)|(\d+)\s*号|S(\d+)|No\.?\s*(\d+)|#\s*(\d+))$", re.I)


def role_of(path):
    """path: 表头路径（从上到下）。返回 (role, sample_id, note)。"""
    if not path:
        return None, None, ""
    leaf = path[-1].strip()
    m = SAMPLE_RE.match(re.sub(r"\s+", "", leaf))
    if m:
        sid = next(g for g in m.groups()[1:] if g)
        return "sample", sid, ""
    for p in reversed(path):
        n = norm_text(p)
        for role, words in ROLE_WORDS:
            for w_ in words:
                if n.startswith(w_):
                    note = p.strip()[len(w_):] if p.strip().lower().startswith(w_) else ""
                    note = re.sub(r"^[\s：:（(]+|[）)\s]+$", "", note) if note else ""
                    if role == "limit":
                        if len(path) > 1:
                            break
                        # “极值最小 / 极值最大” is one header cell holding a bound direction.
                        if re.match(r"^(最小|下限|低|min)", note, re.I):
                            return "min", None, note
                        if re.match(r"^(最大|上限|高|max)", note, re.I):
                            return "max", None, note
                    return role, None, note
    return None, None, ""


def is_sheet_table(tid):
    return bool(SHEET_TABLE_RE.fullmatch(tid or ""))


def _sheet_grid(sheet):
    """Spreadsheet rows as a rectangular grid, filling merged ranges like a Word table."""
    rows = sheet.get("rows") or []
    ncols = max([sheet.get("ncols") or 0] + [len(row) for row in rows])
    grid = [[row[c] if c < len(row) else None for c in range(ncols)] for row in rows]
    for ref in sheet.get("merges") or []:
        m = re.fullmatch(r"\$?([A-Za-z]+)\$?(\d+):\$?([A-Za-z]+)\$?(\d+)", str(ref))
        if not m:
            continue
        r0, c0, r1, c1 = int(m.group(2)) - 1, col_index(m.group(1)), int(m.group(4)) - 1, col_index(m.group(3))
        if not (0 <= r0 <= r1 < len(grid) and 0 <= c0 <= c1 < ncols):
            continue
        value = grid[r0][c0]
        if value in (None, ""):
            continue
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if grid[r][c] in (None, ""):
                    grid[r][c] = value
    return grid


def sheet_header_row(grid):
    """The row that names the parameter, condition, limits and unit columns."""
    best = None
    for r in range(min(12, len(grid))):
        values = [str(v).strip() for v in grid[r] if v is not None and str(v).strip()]
        if len(values) < 2:
            continue
        roles = {role_of([v])[0] for v in values}
        roles.discard(None)
        if not roles & {"name", "symbol"} or len(roles & set(HEADER_FIELDS)) < 2:
            continue
        score = sum(ROLE_SCORE.get(x, 0) for x in roles)
        if best is None or score > best[0]:
            best = (score, r)
    return best[1] if best else None


def sheet_block(sheet, tid):
    """Expose one worksheet as a table block so the same spec-table planner can read it.

    Only the header row(s) and data rows are published. Form rows above the header stay out of
    the column paths, and a trailing free-text note is not treated as a parameter row."""
    grid = _sheet_grid(sheet)
    hdr = sheet_header_row(grid)
    if hdr is None:
        return None
    ncols = max([sheet.get("ncols") or 0] + [len(row) for row in grid])
    header_rows = [hdr]
    name_cols = [c for c in range(ncols) if c < len(grid[hdr]) and role_of([str(grid[hdr][c] or "")])[0] in ("name", "symbol")]
    last = hdr
    for r in range(hdr + 1, len(grid)):
        values = [v for v in grid[r] if v is not None and str(v).strip()]
        named = any(c < len(grid[r]) and grid[r][c] not in (None, "") for c in name_cols)
        if len(values) >= 2 or named:
            last = r
    if last <= hdr:
        return None
    data_rows = []
    for r in range(hdr + 1, last + 1):
        values = [v for v in grid[r] if v is not None and str(v).strip()]
        if len(values) >= 2 or any(c < len(grid[r]) and grid[r][c] not in (None, "") for c in name_cols):
            data_rows.append(r)
    if not data_rows:
        return None
    cells = []
    for r in header_rows + data_rows:
        for c in range(ncols):
            value = grid[r][c]
            if value in (None, ""):
                continue
            text = str(value)
            cells.append({"r": r, "c": c, "text": text, "runs": [[text, ""]]})
    return {"id": tid, "t": "tbl", "cap": sheet.get("name") or tid, "nrows": last + 1, "ncols": ncols,
            "hdr": hdr + 1, "header_rows": header_rows, "cells": cells,
            "skip_rows": sorted(set(range(hdr + 1, last + 1)) - set(data_rows))}


def source_row_ref(model, tid, row, ncols=None):
    """A stable source reference for a whole row, on Word tables and worksheets alike."""
    if is_sheet_table(tid):
        block = model.by[tid]
        ncols = ncols or block.get("ncols") or 1
        return "%s!A%d:%s%d" % (block.get("cap") or tid, row + 1, col_letter(max(0, ncols - 1)), row + 1)
    return "%s.R%d" % (tid, row)


def source_cell_ref(model, tid, row, col):
    if is_sheet_table(tid):
        return "%s!%s%d" % (model.by[tid].get("cap") or tid, col_letter(col), row + 1)
    return "%s.R%d.C%d" % (tid, row, col)


def map_columns(src_cols, tgt_cols):
    """src_cols/tgt_cols: [{'c', 'path'}]。返回 {目标c: {'from': [源c...], 'role'}} 与未映射信息。"""
    src_roles = {}
    for c in src_cols:
        role, sid, note = role_of(c["path"])
        c["role"], c["sid"], c["note"] = role, sid, note
        if role and role not in src_roles:
            src_roles[role] = c
    mapping, unmapped = {}, []
    tgt_roles = set()
    for c in tgt_cols:
        role, sid, note = role_of(c["path"])
        c["role"], c["sid"], c["note"] = role, sid, note
        tgt_roles.add(role)
    for c in tgt_cols:
        role = c["role"]
        if role == "name":
            frm = [src_roles["name"]["c"]] if "name" in src_roles else []
            if "symbol" in src_roles and "symbol" not in tgt_roles:
                frm.append(src_roles["symbol"]["c"])         # 目标无“符号”列时并入参数列（如“TTL输入高电平电压VIH”）
            if frm:
                mapping[c["c"]] = {"from": frm, "role": role}
        elif role in src_roles and role not in ("sample", "measured", "remark"):
            mapping[c["c"]] = {"from": [src_roles[role]["c"]], "role": role}
        elif role in ("sample", "measured"):
            mapping[c["c"]] = {"from": [], "role": "sample", "sid": c["sid"]}
        else:
            unmapped.append(c["c"])
    return mapping, unmapped


def table_columns(model, tid):
    """源表列：[{'c','path'}]（按表头行拼路径）。"""
    t = model.by[tid]
    grid, runs, origin = model.table_grid(tid)
    cols = []
    for c in range(t["ncols"]):
        path, seen = [], set()
        for r in range(t.get("hdr", 1)):
            o = origin[r][c]
            if o and o not in seen and grid[r][c] and grid[r][c].strip():
                seen.add(o)
                path.append(grid[r][c].strip())
        cols.append({"c": c, "path": path})
    # 合并的列（同一原点）只保留第一列
    out, seen = [], set()
    for c in cols:
        o = origin[t.get("hdr", 1) - 1][c["c"]] if t.get("hdr", 1) else None
        key = (o, tuple(c["path"]))
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def header_runs(model, tid, col):
    """源表某列表头的 runs（用于把“条件：除另有规定外…”中的说明带到目标表头）。"""
    t = model.by[tid]
    grid, runs, origin = model.table_grid(tid)
    for r in range(t.get("hdr", 1)):
        if runs[r][col]:
            return runs[r][col]
    return []


def logical_rows(model, tid):
    """源表数据行（含续表、去表头与表注行），每行为 {c: (text, runs)}，纵向合并向下填充。"""
    ids = [tid] + [b["id"] for b in model.by.values() if b.get("cont") == tid]
    rows = []
    for x in ids:
        t = model.by[x]
        grid, runs, origin = model.table_grid(x)
        skip_rows = set(t.get("skip_rows") or ())
        for r in range(t.get("hdr", 1), t["nrows"]):
            if r == t.get("foot_row") or r in skip_rows:
                continue
            row = {}
            for c in range(t["ncols"]):
                row[c] = (grid[r][c] or "", runs[r][c] or [])
            # 跳过整行合并的说明行
            texts = {row[c][0] for c in row}
            if len(texts) == 1 and t["ncols"] > 2 and r == t["nrows"] - 1:
                continue
            rows.append({"table": x, "r": r, "cells": row})
    return rows, ids


def footnotes(model, tid):
    ids = [tid] + [b["id"] for b in model.by.values() if b.get("cont") == tid]
    out = {}
    for x in ids:
        for f in model.by[x].get("foot", []) or []:
            for part in re.split(r"\n", f):
                m = re.match(r"^\s*([a-z])\s*[.:：、)）]?\s*(.+)$", part.strip())
                if m:
                    out[m.group(1)] = m.group(2).strip()
    body = [b for b in model.m.get("blocks", [])
            if not b.get("in") and (b["t"] != "p" or b.get("text", "").strip())]
    for i, block in enumerate(body):
        if block["id"] not in ids or i + 1 >= len(body):
            continue
        note = body[i + 1]
        match = re.match(r"^\s*注\s*[：:]\s*([a-z])\s+(.+)$", note.get("text", "")) if note["t"] == "p" else None
        if match:
            out.setdefault(match[1], match[2].strip())
    return out


def split_symbol_mark(symbol, footnotes):
    """Strip a leading plain-text footnote only when the corresponding note is present."""
    if len(symbol) >= 2 and symbol[0] in footnotes and symbol[1].isupper():
        return symbol[1:], symbol[0]
    return symbol, ""


def strip_marks(runs):
    """去掉表注上标（如 'a'），返回 (runs, marks)。"""
    out, marks = [], []
    for t, f in runs:
        if "^" in f and re.fullmatch(r"[a-z,，]+", t.strip() or "-"):
            marks.extend(x for x in re.split(r"[,，]", t.strip()) if x)
            continue
        out.append([t, f])
    return out, marks


def table_score(model, tid, tgt_cols, keywords=""):
    """评估源表与目标填写区的匹配度（列语义覆盖 + 题注关键词）。"""
    from .common import contains_score
    cols = table_columns(model, tid)
    mapping, unmapped = map_columns([dict(c) for c in cols], [dict(c) for c in tgt_cols])
    filled = sum(1 for v in mapping.values() if v["from"])
    need = sum(1 for c in tgt_cols if role_of(c["path"])[0] not in ("sample", "measured", None))
    s = filled / max(1, need)
    cap = model.by[tid].get("cap", "")
    if keywords and cap:
        s += 0.5 * contains_score(keywords, cap)
    return s
