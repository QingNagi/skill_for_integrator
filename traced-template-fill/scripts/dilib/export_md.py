# -*- coding: utf-8 -*-
"""docx -> Markdown（标题、段落、表格、图片、题注），用于“其他格式输出”或给小模型阅读。"""
from __future__ import annotations

import hashlib
import os
from urllib.parse import quote

from .content import Model, render_runs
from .read_docx import DocxReader
from . import fs


def _publish_bytes(path, data):
    parent = os.path.dirname(os.path.abspath(path))
    with fs.named_temporary_file(dir=parent, prefix=".di-", delete=False) as stream:
        temp = stream.name
    try:
        fs.write_bytes(temp, data)
        fs.replace(temp, path)
    finally:
        fs.unlink(temp, missing_ok=True)


def docx_to_md(path, out_path, *, assets=None):
    out_path = os.path.abspath(out_path)
    media = os.path.splitext(out_path)[0] + "_图片"
    rd = DocxReader(path)
    m = rd.read()
    md = Model(m, "X")
    images = {info["id"]: info for info in rd.images.values() if info["kind"] != "chart"}
    emitted = {}

    def image_link(iid):
        info = images.get(iid)
        if info is None:
            return None
        if iid not in emitted:
            data = rd.pkg.parts[info["part"]]
            tag = hashlib.sha256(data).hexdigest()[:16]
            file = os.path.join(media, "%s-%s.%s" % (iid, tag, info["ext"]))
            fs.makedirs(media, exist_ok=True)
            _publish_bytes(file, data)
            emitted[iid] = file
        relative = os.path.relpath(emitted[iid], os.path.dirname(out_path)).replace("\\", "/")
        return "![%s](%s)" % (iid, quote(relative))

    def show_text(block, *, include_images=True):
        parts = []
        linked = set()
        for text, flags in block.get("runs") or [(block["text"], "")]:
            if flags.startswith("@"):
                if not include_images:
                    continue
                linked.add(flags[1:])
                link = image_link(flags[1:])
                if link:
                    parts.append(link)
                    continue
            parts.append(render_runs(((text, flags),)))
        if include_images:
            for iid in block.get("imgs", ()):
                if iid not in linked:
                    link = image_link(iid)
                    if link:
                        parts.append(link)
        return "".join(parts)

    heads = {s["start"]: s for s in m["sections"] if s.get("in", "body") == "body"}
    lines = []
    for b in m["blocks"]:
        if b.get("in"):
            continue
        if b["t"] == "p":
            txt = show_text(b)
            if not txt.strip():
                lines.append("")
                continue
            if b["id"] in heads:
                lines.append("#" * min(6, heads[b["id"]].get("depth", 0) + 1) + " " + ((b.get("label", "") + " ") if b.get("label") else "") + txt.strip())
            elif b.get("cap"):
                lines.append("**%s**" % (((b.get("label", "") + " ") if b.get("label") else "") + txt.strip()))
            else:
                lines.append(((b.get("label", "") + " ") if b.get("label") else "") + txt)
            lines.append("")
        elif b["t"] == "tbl":
            _, _, origin = md.table_grid(b["id"], fill_merged=True)
            cells = {(c["r"], c["c"]): c for c in b["cells"]}
            for r in range(b["nrows"]):
                row = []
                for c in range(b["ncols"]):
                    o = origin[r][c]
                    if o is None or o[1] != c:
                        row.append("")       # 横向合并的后续列留空
                    else:
                        cell = show_text(cells[o], include_images=o[0] == r)
                        row.append(cell.replace("\n", "<br>").replace("|", "\\|"))
                lines.append("| " + " | ".join(row) + " |")
                if r == 0:
                    lines.append("|" + "---|" * b["ncols"])
            lines.append("")
    _publish_bytes(out_path, ("\n".join(lines).strip() + "\n").encode("utf-8"))
    if assets is not None:
        assets.extend(emitted.values())
    return out_path
