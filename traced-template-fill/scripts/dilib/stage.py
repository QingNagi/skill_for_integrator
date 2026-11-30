"""Keep native Office processes within their path and trust boundaries."""
from __future__ import annotations

import configparser
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

from . import fs
from .child_process import run_child
from .names import units


LIMITS = {"word": 259, "excel": 218, "wps_word": 259, "wps_excel": 218,
          "wordconv": 259, "powershell": 259, "libreoffice": 259}
_DIRECTORY_LIMIT = 247
_PREFIX = "di_stage_"
_WORKSPACE = re.compile(r"di_stage_[a-z0-9_]{8}\Z")
_ATTACHMENT_CACHE = {"content.outlook", "content.ie5", "inetcache", "temporary internet files"}
_MAX_ZONE_BYTES = 16 * 1024
PROTECTED_FILE = "输入属于受保护文件，请在 Office 中打开确认后另存，再使用该副本"


def mode():
    return "auto" if os.environ.get("DI_OFFICE_STAGE", "").strip().lower() == "auto" else "always"


def needs_input_copy(path, engine):
    raw = os.fsdecode(path)
    absolute = os.path.abspath(fs.plain(path))
    if mode() == "always" or units(absolute) > LIMITS[engine]:
        return True
    # A raw path travels in a PowerShell tab-separated job file or a native command line.
    return (raw != fs.plain(path) or any(ch in absolute for ch in "\t\r\n")
            or (os.name != "nt" and not absolute.isascii()))


def drive_type(path):
    import ctypes as ct
    from ctypes import wintypes as wt
    get_type = ct.WinDLL("kernel32", use_last_error=True).GetDriveTypeW
    get_type.argtypes, get_type.restype = (wt.LPCWSTR,), wt.UINT
    return get_type(path.anchor)


def _unc_path(path):
    if path.drive.startswith("\\\\"):
        return path
    import ctypes as ct
    from ctypes import wintypes as wt
    get_connection = ct.WinDLL("mpr", use_last_error=True).WNetGetConnectionW
    get_connection.argtypes = (wt.LPCWSTR, wt.LPWSTR, ct.POINTER(wt.DWORD))
    get_connection.restype = wt.DWORD
    size = wt.DWORD(32768)
    buf = ct.create_unicode_buffer(size.value)
    if get_connection(path.drive, buf, ct.byref(size)) == 0 and buf.value.startswith("\\\\"):
        return Path(buf.value) / path.relative_to(path.anchor)
    return None


def _network_zone(path):
    """Use Windows PowerShell and pass a file URI on stdin, never as code."""
    unc = _unc_path(path)
    if unc is None:
        return None
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    if not powershell.is_absolute() or not fs.is_file(powershell):
        return None
    command = "$ErrorActionPreference = 'Stop'; [int][System.Security.Policy.Zone]::CreateFromUrl([Console]::In.ReadToEnd()).SecurityZone"
    try:
        # Windows zone mappings are defined for the network resource. Using the share root
        # also avoids URL length limits unrelated to the origin of a file on that share.
        uri = Path(unc.anchor).as_uri().encode("ascii")
        run = run_child([str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
                        timeout=15, input_bytes=uri)
        if run.returncode == 0 and run.stdout.strip() in (b"1", b"2"):
            return int(run.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return None


def _cache_path(path):
    return bool(_ATTACHMENT_CACHE.intersection(part.casefold() for part in path.parts))


def _supports_streams(path):
    import ctypes as ct
    from ctypes import wintypes as wt
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    volume = kernel.GetVolumePathNameW
    volume.argtypes, volume.restype = (wt.LPCWSTR, wt.LPWSTR, wt.DWORD), wt.BOOL
    root = ct.create_unicode_buffer(32768)
    if not volume(str(fs.storage(path)), root, len(root)):
        raise ct.WinError(ct.get_last_error())
    volume_info = kernel.GetVolumeInformationW
    volume_info.argtypes = (wt.LPCWSTR, wt.LPWSTR, wt.DWORD, ct.POINTER(wt.DWORD),
                            ct.POINTER(wt.DWORD), ct.POINTER(wt.DWORD), wt.LPWSTR, wt.DWORD)
    volume_info.restype = wt.BOOL
    flags = wt.DWORD()
    if not volume_info(root.value, None, 0, None, None, ct.byref(flags), None, 0):
        raise ct.WinError(ct.get_last_error())
    return bool(flags.value & 0x00040000)  # FILE_NAMED_STREAMS


def _zone_data(path):
    try:
        with fs.open(str(path) + ":Zone.Identifier", "rb") as stream:
            return stream.read(_MAX_ZONE_BYTES + 1)
    except FileNotFoundError:
        return None
    except OSError as exc:
        # Some FAT and exFAT drivers reject stream syntax with INVALID_NAME or NOT_SUPPORTED.
        if getattr(exc, "winerror", None) in (50, 123) and not _supports_streams(path):
            return None
        raise


def _safe_zone(data):
    if data is None:
        return True
    if len(data) > _MAX_ZONE_BYTES:
        return False
    settings = configparser.ConfigParser(interpolation=None)
    try:
        settings.read_string(data.decode("utf-8-sig"))
        return settings.get("ZoneTransfer", "ZoneId", fallback="") in {"0", "1", "2"}
    except (configparser.Error, UnicodeError):
        return False


def check_input(path):
    """Validate the original location and return its resolved path and any network zone."""
    original = Path(os.path.abspath(fs.plain(path)))
    resolved = fs.resolve(original, strict=True)
    if not fs.is_file(resolved):
        raise OSError("转换输入必须是文件：%s" % original)
    if os.name != "nt":
        return resolved, None
    zones = set()
    for location in dict.fromkeys((original, resolved)):
        if _cache_path(location):
            raise OSError(PROTECTED_FILE)
        kind = drive_type(location)
        if kind == 4 or location.drive.startswith("\\\\"):
            zone = _network_zone(location)
            if zone is None:
                raise OSError(PROTECTED_FILE)
            zones.add(zone)
        elif kind not in (2, 3):
            raise OSError(PROTECTED_FILE)
    if not _safe_zone(_zone_data(resolved)):
        raise OSError(PROTECTED_FILE)
    # If two aliases disagree, keep the intranet classification.
    return resolved, min(zones, default=None)


def unblock(path):
    """Remove an Internet/restricted Zone.Identifier from a local work file after explicit approval.

    Returns a short status line. Network shares, Office attachment caches and non-local drives
    are refused: copy those into the project first."""
    original = Path(os.path.abspath(fs.plain(path)))
    resolved = fs.resolve(original, strict=True)
    if not fs.is_file(resolved):
        raise OSError("不是文件：%s" % original)
    if os.name != "nt":
        return "%s 不是 Windows 文件，不需要解除下载标记" % original.name
    data = _zone_data(resolved)
    if data is None:
        return "%s 没有下载标记" % original.name
    if _safe_zone(data):
        return "%s 的来源标记为本地/内网，不需要解除" % original.name
    for location in dict.fromkeys((original, resolved)):
        if _cache_path(location) or drive_type(location) not in (2, 3) or location.drive.startswith("\\\\"):
            raise OSError("%s 位于网络共享或 Office 缓存，请先复制到本地项目目录再解除标记" % original)
    fs.unlink(str(resolved) + ":Zone.Identifier", missing_ok=True)
    return "已解除 %s 的下载标记（原件内容未改）" % original.name


def copy_with_streams(source, target):
    if os.name != "nt":
        fs.copyfile(source, target)
        return
    import ctypes as ct
    from ctypes import wintypes as wt
    copy = ct.WinDLL("kernel32", use_last_error=True).CopyFileW
    copy.argtypes = (wt.LPCWSTR, wt.LPCWSTR, wt.BOOL)
    copy.restype = wt.BOOL
    before = _zone_data(source)
    if not copy(str(fs.storage(source)), str(fs.storage(target)), True):
        raise ct.WinError(ct.get_last_error())
    if before != _zone_data(target):
        raise OSError("暂存未能完整保留输入文件的来源标记")


def prepare_input(path, work, engine, index=0, *, force=False):
    source, zone = check_input(path)
    if not force and zone is None and not (needs_input_copy(path, engine) or needs_input_copy(source, engine)):
        return source
    if fs.stat(source).st_size > fs.disk_usage(work).free:
        raise OSError("暂存目录空间不足，请设置 DI_SHORT_DIR 指向有足够空间的本地目录")
    suffix = source.suffix.lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,10}", suffix):
        suffix = ".bin"
    target = Path(work) / ("in%d" % index + suffix)
    copy_with_streams(source, target)
    if os.name == "nt":
        copied = _zone_data(target)
        if not _safe_zone(copied):
            raise OSError(PROTECTED_FILE)
        if zone is not None and copied is None:
            fs.write_bytes(str(target) + ":Zone.Identifier", b"[ZoneTransfer]\r\nZoneId=%d\r\n" % zone)
    return target


def _remaining(root, engine):
    overhead = len(_PREFIX) + 8 + 2
    deepest = 160 if engine == "libreoffice" else 24
    return min(LIMITS[engine] - units(str(root)) - overhead - deepest,
               _DIRECTORY_LIMIT - units(str(root)) - overhead - deepest)


def _roots():
    if explicit := os.environ.get("DI_SHORT_DIR"):
        return [explicit]
    roots = []
    if os.name == "nt" and (local := os.environ.get("LOCALAPPDATA")):
        roots.append(os.path.join(local, "Temp"))
    elif os.name != "nt" and (runtime := os.environ.get("XDG_RUNTIME_DIR")):
        roots.append(runtime)
    try:
        roots.append(tempfile.gettempdir())
    except OSError:
        pass
    return list(dict.fromkeys(roots))


def _select_root(engine):
    for root in _roots():
        try:
            if not os.path.isabs(root):
                continue
            path = fs.resolve(root, strict=True)
            if (fs.is_dir(path) and _remaining(path, engine) >= 0
                    and not any(ch in str(path) for ch in "\t\r\n")
                    and (drive_type(path) == 3 and not _cache_path(path) if os.name == "nt" else str(path).isascii())):
                return path
        except (OSError, ValueError):
            continue
    raise OSError("找不到适合 %s 的短暂存目录，请设置 DI_SHORT_DIR 为较短的本地目录" % engine)


def describe():
    engines = {}
    for engine, limit in LIMITS.items():
        details = {"root": None, "root_units": None, "remaining": None, "limit": limit}
        try:
            root = _select_root(engine)
            details.update(root=str(root), root_units=units(str(root)), remaining=_remaining(root, engine))
        except OSError as exc:
            details["error"] = str(exc)
        engines[engine] = details
    return {"mode": mode(), "engines": engines}


def _remove_workspace(path):
    if os.name != "nt":
        fs.rmtree(path)
        return

    def retry_read_only(remove, target, error):
        exc = error[1]
        if isinstance(exc, PermissionError):
            info = fs.lstat(target)
            attributes = info.st_file_attributes
            if (stat.S_ISREG(info.st_mode) and attributes & stat.FILE_ATTRIBUTE_READONLY
                    and not attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                fs.storage(target).chmod(stat.S_IWRITE)
                remove(target)
                return
        raise exc

    fs.rmtree(path, onerror=retry_read_only)


def _clean_stale(root):
    cutoff = time.time() - 24 * 60 * 60
    for path in fs.iterdir(root):
        if not _WORKSPACE.fullmatch(path.name):
            continue
        try:
            info = fs.lstat(path)
            if (stat.S_ISDIR(info.st_mode) and info.st_mtime < cutoff
                    and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                _remove_workspace(path)
        except OSError:
            continue


@contextmanager
def workspace(engine):
    root = _select_root(engine)
    _clean_stale(root)
    try:
        work = fs.mkdtemp(prefix=_PREFIX, dir=root)
    except OSError as exc:
        raise OSError("无法创建 %s 的暂存目录，请检查 DI_SHORT_DIR（%s）" % (engine, exc)) from exc
    try:
        yield Path(work)
    finally:
        try:
            _remove_workspace(work)
        except OSError as exc:
            print("Office 暂存目录未能清理：%s（%s）" % (work, exc), file=sys.stderr)


def _resource_files(folder, paths):
    files = {}
    for path in paths:
        info = fs.lstat(path)
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError("HTML 资源目录包含重解析点或符号链接")
        if stat.S_ISDIR(info.st_mode):
            files.update(_resource_files(folder, fs.iterdir(path)))
        elif stat.S_ISREG(info.st_mode):
            digest = hashlib.sha256()
            with fs.open(path, "rb") as stream:
                for block in iter(lambda: stream.read(1 << 20), b""):
                    digest.update(block)
            files[path.relative_to(folder).as_posix()] = digest.hexdigest()
        else:
            raise OSError("HTML 资源必须是普通文件")
    return files


def _publish_html_resources(source, parent):
    # Word generates a companion directory. LibreOffice may generate image files beside the HTML.
    companions = [path for path in fs.iterdir(source.parent) if path != source
                  and path.name.startswith((source.stem + "_", source.stem + "."))]
    if not companions:
        return
    files = _resource_files(source.parent, companions)
    if not files:
        return
    digest = hashlib.sha256(repr(sorted(files.items())).encode("utf-8", "surrogatepass")).hexdigest()[:20]
    published = parent / ("di_assets_" + digest)
    if not fs.exists(published):
        with fs.temporary_directory(prefix="di_assets_", dir=parent) as scratch:
            temporary = Path(scratch) / "html"
            for name in files:
                target = temporary / name
                fs.makedirs(target.parent, exist_ok=True)
                fs.copyfile(source.parent / name, target)
            try:
                fs.rename(temporary, published)
            except OSError:
                if not fs.exists(published):
                    raise
    # Reuse identical assets when two exports race or the same document is exported again.
    if not fs.is_dir(published) or fs.is_symlink(published):
        raise OSError("HTML 资源的目标目录不可用")
    if _resource_files(published, [published]) != files:
        raise OSError("已有 HTML 资源与转换结果不匹配")
    html = fs.read_bytes(source)
    encoding = "utf-16-le" if html.startswith(b"\xff\xfe") else "utf-16-be" if html.startswith(b"\xfe\xff") else "utf-8"
    references = {}
    for companion in companions:
        for name in (companion.name, quote(companion.name)):
            references[name.encode(encoding)] = (published.name + "/" + name).encode(encoding)
    pattern = re.compile(b"|".join(re.escape(name) for name in sorted(references, key=len, reverse=True)))
    fs.write_bytes(source, pattern.sub(lambda match: references[match[0]], html))


def require_output(source):
    if fs.is_symlink(source) or not fs.is_file(source) or not fs.stat(source).st_size:
        raise OSError("办公软件未生成有效输出")


def publish(source, destination):
    require_output(source)
    parent = Path(os.path.abspath(fs.plain(destination))).parent
    fs.makedirs(parent, exist_ok=True)
    if Path(source).suffix.lower() in {".html", ".htm"}:
        _publish_html_resources(Path(source), parent)
    with fs.named_temporary_file(prefix=".di_", dir=parent, delete=False) as stream:
        sibling = stream.name
    try:
        fs.copyfile(source, sibling)
        fs.replace(sibling, destination)
    finally:
        fs.unlink(sibling, missing_ok=True)
