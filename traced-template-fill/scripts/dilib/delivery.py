# -*- coding: utf-8 -*-
"""把草稿和终稿放到用户要用的位置。

任务目录继续保存审核报告、决定记录和全部版本，便于复核。交付副本默认放在模板所在
目录（没有可写目录时放在发起任务的工作目录），每份文件只保留一种格式。"""
from __future__ import annotations

import os

from . import fs
from .common import lock_file_of
from .names import fit_name


def destination(job):
    """返回交付目录；任务目录内交付时返回 None。"""
    mode = (job.data.get("delivery") or "beside").lower()
    if mode == "job":
        return None
    if mode == "workspace":
        return job.data.get("workspace") or os.getcwd()
    target_dir = os.path.dirname(job.data["target"]["path"])
    return target_dir or job.data.get("workspace") or os.getcwd()


def _atomic_copy(src, dst):
    tmp = dst + ".di-tmp-%d" % os.getpid()
    fs.copy2(src, tmp)
    fs.replace(tmp, dst)


def _copy_file(src, dst, warnings):
    if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
        return False
    if lock_file_of(dst):
        warnings.append("%s 正在 Word/WPS 中打开，交付副本没有覆盖；关闭后重新生成即可" % os.path.basename(dst))
        return False
    try:
        if fs.exists(dst) and fs.stat(dst).st_mtime > fs.stat(src).st_mtime + 1:
            warnings.append("%s 比任务目录里的版本新，未覆盖；如需按这份交付副本定稿，请用 final --draft 指定它" %
                            os.path.basename(dst))
            return False
    except OSError:
        pass
    try:
        fs.makedirs(os.path.dirname(dst), exist_ok=True)
        _atomic_copy(src, dst)
        return True
    except OSError as exc:
        warnings.append("无法写入交付副本 %s：%s" % (dst, exc))
        return False


def _copy_snapshots(src, dst, warnings):
    if not fs.is_dir(src):
        return None
    try:
        fs.makedirs(dst, exist_ok=True)
    except OSError as exc:
        warnings.append("无法建立来源快照目录 %s：%s" % (dst, exc))
        return None
    for root, _dirs, files in fs.walk(src):
        rel = os.path.relpath(root, src)
        target_root = dst if rel == "." else os.path.join(dst, rel)
        try:
            fs.makedirs(target_root, exist_ok=True)
        except OSError as exc:
            warnings.append("无法建立来源快照目录 %s：%s" % (target_root, exc))
            continue
        for name in files:
            if name.startswith("~$"):
                continue
            _copy_file(os.path.join(root, name), os.path.join(target_root, name), warnings)
    return dst


def latest_delivered_draft(job):
    for item in reversed(job.data.get("delivered", []) or []):
        path = item.get("path")
        if item.get("kind") == "draft" and path and fs.is_file(path):
            return path
    return None


def deliver_draft(job, draft):
    """复制草稿及其来源快照；返回交付路径和提示。"""
    dest_dir = destination(job)
    result = {"mode": job.data.get("delivery") or "beside", "delivered": False,
              "draft": draft, "snapshots": os.path.join(os.path.dirname(draft), "源文件快照"),
              "warnings": []}
    if dest_dir is None:
        return result
    docx = os.path.join(dest_dir, fit_name(job.stem, "_草稿.docx"))
    if _copy_file(draft, docx, result["warnings"]):
        result.update(delivered=True, draft=docx, dir=dest_dir)
        snapshots = _copy_snapshots(result["snapshots"], os.path.join(dest_dir, "源文件快照"), result["warnings"])
        if snapshots:
            result["snapshots"] = snapshots
        job.data.setdefault("delivered", []).append({"kind": "draft", "path": docx,
                                                     "snapshots": result["snapshots"]})
        # final --draft may be pointed at the delivered copy; map it back to the version whose
        # receipts and unverified list were registered in the task directory.
        job.data.setdefault("delivery_versions", {})[os.path.basename(docx)] = os.path.basename(draft)
        if hasattr(job, "save"):
            job.save()
    return result


def deliver_final(job, files, formats=None):
    """复制终稿文件；formats 给出时只交付用户要求的格式。"""
    dest_dir = destination(job)
    result = {"mode": job.data.get("delivery") or "beside", "delivered": [], "warnings": []}
    if dest_dir is None:
        return result
    wanted = {"." + fmt.lower().lstrip(".") for fmt in formats or []}
    for src in files:
        if not fs.is_file(src):
            continue
        if wanted and os.path.splitext(src)[1].lower() not in wanted:
            continue
        dst = os.path.join(dest_dir, os.path.basename(src))
        if _copy_file(src, dst, result["warnings"]):
            result["delivered"].append(dst)
    if result["delivered"]:
        job.data.setdefault("delivered", []).append({"kind": "final", "files": result["delivered"]})
        if hasattr(job, "save"):
            job.save()
    return result
