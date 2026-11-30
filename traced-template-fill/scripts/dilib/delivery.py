# -*- coding: utf-8 -*-
"""把任务产物复制到所选交付目录，保留审核链接。"""
from __future__ import annotations

import os
import zipfile

from . import fs
from .common import DIError, lock_file_of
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
    with fs.named_temporary_file(prefix=".di-tmp-", dir=os.path.dirname(dst), delete=False) as stream:
        tmp = stream.name
    try:
        fs.copy2(src, tmp)
        fs.replace(tmp, dst)
    finally:
        fs.unlink(tmp, missing_ok=True)


def _copy_file(src, dst, warnings):
    if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
        return True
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


def _same_streams(left, right):
    while chunk := left.read(1024 * 1024):
        if chunk != right.read(len(chunk)):
            return False
    return not right.read(1)


def _same_snapshot(src, dst):
    if fs.is_symlink(dst) or not fs.is_file(dst):
        return False
    if fs.stat(src).st_size == fs.stat(dst).st_size:
        with fs.open(src, "rb") as left, fs.open(dst, "rb") as right:
            if _same_streams(left, right):
                return True
    if os.path.splitext(src)[1].lower() != ".docx":
        return False
    # Generated Word snapshots can have different ZIP timestamps while each
    # part, including all bookmarked anchors and relationships, is identical.
    from .ooxml import validate_package_limits
    try:
        with fs.zip_open(src) as left, fs.zip_open(dst) as right:
            validate_package_limits(left)
            validate_package_limits(right)
            old = sorted(left.infolist(), key=lambda info: info.filename)
            new = sorted(right.infolist(), key=lambda info: info.filename)
            if len(old) != len(new):
                return False
            for a, b in zip(old, new):
                if (a.filename, a.file_size, a.CRC) != (b.filename, b.file_size, b.CRC):
                    return False
                with fs.zip_member(left, a) as first, fs.zip_member(right, b) as second:
                    if not _same_streams(first, second):
                        return False
            return True
    except (DIError, OSError, RuntimeError, ValueError, zipfile.BadZipFile):
        return False


def _publish_snapshot(src, dst):
    # Exclusive create prevents concurrent sibling deliveries from replacing
    # immutable evidence, even when neither draft has been delivered yet.
    try:
        out = fs.open(dst, "xb")
    except FileExistsError:
        if _same_snapshot(src, dst):
            return
        raise OSError("存在内容不同的同名来源快照，保留原交付文件")
    try:
        with out, fs.open(src, "rb") as stream:
            fs.copy_stream(stream, out)
    except OSError:
        fs.unlink(dst, missing_ok=True)
        raise


def _copy_snapshots(src, dst, warnings):
    if not fs.is_dir(src):
        return None
    original_warning_count = len(warnings)
    try:
        fs.makedirs(dst, exist_ok=True)
    except OSError as exc:
        warnings.append("无法建立来源快照目录 %s：%s" % (dst, exc))
        return None
    def walk_error(exc):
        warnings.append("⚠ 无法读取来源快照 %s：%s" % (src, exc))

    for root, _dirs, files in fs.walk(src, onerror=walk_error):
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
            try:
                _publish_snapshot(os.path.join(root, name), os.path.join(target_root, name))
            except OSError as exc:
                warnings.append("⚠ 不能交付来源快照 %s：%s" % (os.path.join(target_root, name), exc))
    return dst if len(warnings) == original_warning_count else None


def latest_delivered_draft(job, version_name=None):
    versions = job.data.get("delivery_versions", {})
    for item in reversed(job.data.get("delivered", []) or []):
        path = item.get("path")
        if item.get("kind") == "draft" and path and fs.is_file(path):
            if version_name is None or versions.get(os.path.basename(path)) == version_name:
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
    copied = result["snapshots"]
    if fs.is_dir(copied):
        copied = _copy_snapshots(copied, os.path.join(dest_dir, "源文件快照"), result["warnings"])
        if not copied:
            result["warnings"].append("⚠ 本次请从任务目录交付草稿及配套来源快照。")
            return result
    if _copy_file(draft, docx, result["warnings"]):
        result.update(delivered=True, draft=docx, dir=dest_dir, snapshots=copied)
        delivered = job.data.setdefault("delivered", [])
        record = {"kind": "draft", "path": docx, "snapshots": result["snapshots"]}
        if not delivered or delivered[-1] != record:
            delivered.append(record)
        # final --draft may be pointed at the delivered copy; map it back to the version whose
        # receipts and unverified list were registered in the task directory.
        job.data.setdefault("delivery_versions", {})[os.path.basename(docx)] = os.path.basename(draft)
        if hasattr(job, "save"):
            job.save()
    return result


def deliver_final(job, files, formats=None, *, assets=None):
    """复制终稿文件；formats 给出时只交付用户要求的格式。"""
    dest_dir = destination(job)
    result = {"mode": job.data.get("delivery") or "beside", "delivered": [], "assets": [], "errors": []}
    if dest_dir is None:
        return result
    wanted = {"." + fmt.lower().lstrip(".") for fmt in formats or []}
    for src in files:
        if wanted and os.path.splitext(src)[1].lower() not in wanted:
            continue
        if not fs.is_file(src):
            result["errors"].append("找不到要交付的终稿文件：%s" % src)
            continue
        dst = os.path.join(dest_dir, os.path.basename(src))
        companions = []
        source_assets = (assets or {}).get(src, ())
        for asset in source_assets:
            relative = os.path.relpath(asset, os.path.dirname(src))
            target = os.path.join(dest_dir, relative)
            if _copy_file(asset, target, result["errors"]):
                companions.append(target)
        if len(companions) != len(source_assets):
            continue
        if _copy_file(src, dst, result["errors"]):
            result["delivered"].append(dst)
            result["assets"].extend(companions)
    if result["delivered"]:
        job.data.setdefault("delivered", []).append({"kind": "final", "files": result["delivered"]})
        if hasattr(job, "save"):
            job.save()
    return result
