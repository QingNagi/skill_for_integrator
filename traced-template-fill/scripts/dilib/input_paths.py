"""Resolve file arguments, batch source lists and workspace filename searches."""
import csv
import datetime
import glob
import hashlib
from io import StringIO
import os
import re
import zipfile

from .common import bigrams, extended_path, out, token_scores
from .job import DOC_TYPES


def split_paths(value):
    """An existing literal path wins over the legacy semicolon list syntax."""
    if not value or not value.strip():
        return []
    if (';' not in value and '"' not in value) or extended_path(value).exists():
        return [value]
    return [p for p in next(csv.reader(StringIO(value, newline=""), delimiter=";")) if p.strip()]


def join_paths(paths):
    stream = StringIO(newline="")
    csv.writer(stream, delimiter=";", lineterminator="\n").writerow(paths)
    return stream.getvalue()[:-1]


def expand_pattern(pattern):
    return [pattern] if extended_path(pattern).is_file() else glob.glob(pattern)


VERSION_MARKS = re.compile(r"(?i)(?<![A-Za-z])(?:v|ver|rev)[ ._-]?\d+(?:\.\d+)*|[（(][^（）()]{0,16}(?:版|修订|变更|备案)[^（）()]{0,16}[）)]"
                           r"|第[一二三四五六七八九十\d]+(?:版|次(?:修订|变更))|(?<![A-Za-z])[A-Z]版|20\d{6}")


def file_details(path):
    """Size, time, digest and version marks that tell same-name files apart. Personal metadata is not read."""
    st = os.stat(path)
    info = {"size": st.st_size, "modified": datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
            "marks": VERSION_MARKS.findall(os.path.basename(path))}
    if st.st_size <= 256 * 1024 * 1024:
        digest = hashlib.sha256()
        with open(path, "rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                digest.update(chunk)
        info["sha256"] = digest.hexdigest()
    if path.lower().endswith((".docx", ".docm", ".xlsx", ".xlsm")):
        try:
            with zipfile.ZipFile(path) as archive, archive.open("docProps/core.xml") as core_file:
                core = core_file.read(65536).decode("utf-8", "replace")
        except (OSError, KeyError, zipfile.BadZipFile, RuntimeError):
            core = ""
        for tag, field in (("cp:revision", "revision"), ("cp:version", "version"), ("dcterms:modified", "saved")):
            match = re.search(r"<%s(?:\s[^>]*)?>([^<]{1,40})</%s>" % (tag, tag), core)
            if match:
                info[field] = match.group(1).strip()
    return info


def describe_details(info):
    size = info["size"]
    parts = ["%.1f KB" % (size / 1024) if size < 1024 * 1024 else "%.1f MB" % (size / 1024 / 1024),
             "修改 " + info["modified"]]
    if info.get("sha256"):
        parts.append("SHA-256 " + info["sha256"][:12])
    if info.get("revision"):
        parts.append("修订号 " + info["revision"])
    if info.get("version"):
        parts.append("文档版本 " + info["version"])
    if info.get("saved"):
        parts.append("文档内保存时间 " + info["saved"][:16].replace("T", " "))
    if info.get("marks"):
        parts.append("文件名版本标记 " + "、".join(info["marks"]))
    return " · ".join(parts)


def cmd_find(a):
    dirs = a.dir or [os.getcwd()]
    depth = a.depth if a.depth is not None else (None if a.exact else 2)
    names = {q.casefold() for q in a.query}
    fuzzy_names, fuzzy_stems, queries = set(), set(), []
    if not a.exact:
        for q in a.query:
            stem, ext = os.path.splitext(q)
            fuzzy_names.add(q.lower())
            if ext.lower() in DOC_TYPES:
                fuzzy_stems.add(stem.lower())
            queries.append(bigrams(stem if ext.lower() in DOC_TYPES else q))

    seen, results = set(), []
    excluded = {"整合输出", "_缓存", ".git", "node_modules", ".claude", ".agents", ".codex", ".doc-integrator"}
    for directory in dict.fromkeys(os.path.abspath(d) for d in dirs):
        if not os.path.isdir(directory):
            continue
        base_level = directory.rstrip(os.sep).count(os.sep)
        for root, subdirs, files in os.walk(directory):
            if depth is not None and root.rstrip(os.sep).count(os.sep) - base_level >= depth:
                subdirs.clear()
            else:
                subdirs[:] = [d for d in subdirs if d not in excluded]
            for name in files:
                if name.startswith("~$") or (a.exact and name.casefold() not in names):
                    continue
                stem, ext = os.path.splitext(name)
                if ext.lower() not in DOC_TYPES:
                    continue
                path = os.path.join(root, name)
                key = os.path.normcase(path)
                if key in seen:
                    continue
                seen.add(key)
                score = 1.0
                if not a.exact and name.lower() not in fuzzy_names and stem.lower() not in fuzzy_stems:
                    tokens = bigrams(stem)
                    score = 0.0
                    for query in queries:
                        coverage, similarity = token_scores(query, tokens)
                        score = max(score, coverage * 0.7 + similarity * 0.3)
                if score >= 0.35:
                    results.append((score, path))

    results.sort(key=lambda item: (-item[0], item[1].casefold(), item[1]))
    if not results:
        out("没找到匹配文件。请让用户提供完整路径。")
    limit = a.top if a.top is not None else (None if a.exact else 6)
    details = {}
    for score, path in results[:limit]:
        out("%.2f  %s" % (score, path))
        try:
            details[path] = file_details(path)
            out("      " + describe_details(details[path]))
        except OSError as exc:
            out("      无法读取文件信息：%s" % exc)
    if a.exact:
        groups = {}
        for _, path in results:
            groups.setdefault(os.path.basename(path).casefold(), []).append(path)
        for paths in groups.values():
            if len(paths) < 2:
                continue
            digests = {details.get(p, {}).get("sha256") for p in paths}
            if len(digests) == 1 and None not in digests:
                out("同名文件 %s 的 %d 份内容相同（SHA-256 一致），任选一份即可。" % (os.path.basename(paths[0]), len(paths)))
            else:
                out("有同名文件且内容不同。请把路径、修改时间、摘要和版本标记列给用户，请用户确认需要哪份。")
    elif len(results) > 1 and results[0][0] - results[1][0] < 0.1:
        out("（前几个匹配度接近：如不确定用哪个，请向用户确认）")
