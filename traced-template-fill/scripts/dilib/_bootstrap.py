"""Offline PDF libraries and the pinned local Tesseract executable."""
import base64
import csv
import hashlib
import importlib
import importlib.metadata
import io
import json
import os
import platform
import secrets
import stat
import sys
import sysconfig
import time
import zipfile
from contextlib import contextmanager, ExitStack
from pathlib import Path

from .child_process import tesseract_path
from .common import extended_path as _long
from . import fs

_ROOT = fs.resolve(Path(__file__)).parents[2]
_VENDOR = _ROOT / "vendor"
_notes = []
_cache = {}
OCR_LANGUAGE = "chi_sim+eng"
OCR_DPI = 300


def _note(text):
    if text not in _notes:
        _notes.append(text)


def notes():
    return list(_notes)


def _pin_file(name):
    # A standalone skill carries the trusted pins alongside its configuration.
    path = _ROOT / "config" / name
    return path if fs.is_file(path) else _ROOT / "vendor" / name


def wheel_manifest():
    return json.loads(fs.read_text(_pin_file("wheels.lock.json"), encoding="utf-8"))


def _digest(stream):
    result = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        result.update(chunk)
    return result


def sha256_of(path):
    with fs.open(path, "rb") as stream:
        return _digest(stream).hexdigest()


def is_good(path, size, sha):
    try:
        return fs.stat(path).st_size == size and sha256_of(path) == sha
    except OSError:
        return False


def platform_tag():
    if sys.maxsize <= 2 ** 32:
        return None
    if sys.platform == "win32" and sysconfig.get_platform() == "win-amd64":
        return "win_amd64"
    arch = platform.machine().lower()
    if sys.platform.startswith("linux") and arch in ("x86_64", "aarch64"):
        return "manylinux_" + arch
    return None


def _link(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _verified_cache(dest, archive):
    dest = Path(fs.plain(dest))
    try:
        return _matches_records(dest, archive)
    except (FileNotFoundError, NotADirectoryError):
        # Missing cached files can be restored. A denied read must reach the permission handler.
        return False


def _matches_records(dest, archive):
    info = fs.lstat(dest)
    if not stat.S_ISDIR(info.st_mode) or _link(info):
        return False
    names = {entry.filename for entry in archive.infolist() if not entry.filename.endswith("/")}
    record = next(n for n in names if n.endswith(".dist-info/RECORD"))
    expected = archive.read(record)
    # A cached directory is an import root. Reject injected files and reparse points.
    def raise_read_error(exc):
        raise exc

    actual = set()
    for folder, dirs, files in fs.walk(dest, onerror=raise_read_error):
        for item in dirs + files:
            path = Path(folder) / item
            info = fs.lstat(path)
            if _link(info) or not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
                return False
        actual.update((Path(folder) / item).relative_to(dest).as_posix() for item in files)
    if names != actual or fs.read_bytes(dest / record) != expected:
        return False
    checked = {record}
    for name, h, length in csv.reader(io.StringIO(expected.decode("utf-8"))):
        if name == record:
            continue
        path = dest / name
        if fs.stat(path).st_size != int(length):
            return False
        with fs.open(path, "rb") as src:
            value = base64.urlsafe_b64encode(_digest(src).digest()).decode("ascii").rstrip("=")
        if h != "sha256=" + value:
            return False
        checked.add(name)
    return checked == actual


def _publish_wheel(stage, dest):
    # On Windows a file observer can hold a child without delete sharing.
    # The extracted tree stays private until a single rename succeeds.
    deadline = time.monotonic() + 5
    delay = 0.05
    while True:
        try:
            fs.rename(stage, dest)
            return True
        except OSError as exc:
            if fs.exists(dest):
                return False  # A concurrent publisher won. The caller verifies its tree.
            if getattr(exc, "winerror", None) not in (5, 32, 33) or time.monotonic() >= deadline:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 0.4)


class WheelCacheError(Exception):
    pass


@contextmanager
def _wheel_writer(dest):
    # An OS-owned lock survives process crashes as an unlocked regular file. Warm readers only
    # authenticate the existing tree and need no write access or lock.
    from .runtime_maintenance import _lock
    lock = Path(fs.plain(dest.parent)) / (dest.name + ".lock")
    try:
        fs.lstat(lock)
    except FileNotFoundError:
        try:
            with fs.open(lock, "xb"):
                pass
        except FileExistsError:
            pass
    deadline = time.monotonic() + 30
    with ExitStack() as stack:
        while True:
            try:
                stack.enter_context(_lock(lock, exclusive=True, cache=lock.parent))
                break
            except OSError as exc:
                if not isinstance(exc, BlockingIOError) and getattr(exc, "winerror", None) not in (32, 33):
                    raise
                if time.monotonic() >= deadline:
                    raise WheelCacheError("PDF 组件缓存被占用：%s。请关闭占用程序，或改用其他 DI_CACHE_DIR。" %
                                         fs.plain(dest)) from exc
                time.sleep(0.1)
            except ValueError as exc:
                raise WheelCacheError("PDF 缓存锁无效：%s。请检查该位置或改用其他 DI_CACHE_DIR。" % lock) from exc
        yield


def _install_wheel(cache, dest, archive):
    fs.mkdir(cache, parents=True, exist_ok=True)
    if _verified_cache(dest, archive):
        return
    with _wheel_writer(dest):
        if _verified_cache(dest, archive):
            return
        with fs.temporary_directory(dir=cache) as tmp:
            stage = Path(tmp) / "wheel"
            archive.extractall(fs.storage(stage))
            if not _verified_cache(stage, archive):
                raise ValueError("轮子文件与 RECORD 不一致")
            try:
                fs.lstat(dest)
            except FileNotFoundError:
                pass
            else:
                stale = dest.with_name(dest.name + ".stale-" + secrets.token_hex(8))
                try:
                    fs.rename(dest, stale)
                except OSError as exc:
                    raise WheelCacheError("无法隔离损坏的 PDF 缓存 %s（%s）。请关闭占用程序、检查访问权限，"
                                         "或改用其他 DI_CACHE_DIR。" % (fs.plain(dest), fs.error_message(exc))) from exc
                _note("已隔离旧的 PDF 缓存：%s" % fs.plain(stale))
            if not _publish_wheel(stage, dest) and not _verified_cache(dest, archive):
                raise WheelCacheError("PDF 缓存发布时发生冲突：%s。请重试或改用其他 DI_CACHE_DIR。" % fs.plain(dest))


def _unpack(path, spec, cache):
    name, size, digest, _ = spec
    with fs.open(path, "rb") as stream:
        if path.name != name or os.fstat(stream.fileno()).st_size != size or _digest(stream).hexdigest() != digest:
            raise ValueError("轮子校验失败：" + name)
        stream.seek(0)
        with fs.zip_open(stream) as archive:
            dest = cache / digest
            try:
                _install_wheel(cache, dest, archive)
            except PermissionError:
                raise
            except OSError as exc:
                raise WheelCacheError("无法读写本地 PDF 缓存 %s（%s）。请检查目录和磁盘空间，"
                                     "或改用其他 DI_CACHE_DIR。" % (fs.plain(cache), fs.error_message(exc))) from exc
    return str(dest)


def _vendor_root():
    return _long(os.environ.get("DI_VENDOR_DIR") or _VENDOR)


def _vendor_packages():
    lock = wheel_manifest()
    root = _vendor_root()
    tag = platform_tag()
    full = fs.is_dir(root / "wheels" / (tag or "unsupported")) and sys.version_info[:2] == (3, 14)
    packages = [(root / "py", spec) for key, spec in lock["pure"].items()
                if full or key in ("pypdf", "typing_extensions")]
    if full:
        packages.extend((root / "wheels" / tag, spec) for spec in lock["native"][tag].values())
    return full, packages


def delivery_mode():
    """Source installs use host libraries; kits keep their advertised dependency set."""
    if os.environ.get("DI_NO_VENDOR"):
        return "system"
    if fs.is_dir(_ROOT / "runtime/python"):
        return "full"
    marker = _vendor_root() / "pdf-mode.txt"
    if fs.is_file(marker):
        mode = fs.read_text(marker, encoding="ascii").strip()
        if mode not in ("full", "lite"):
            from .common import DIError
            raise DIError("PDF 组件清单损坏，请恢复离线套装。")
        return mode
    return "source"


def pdf_cache_dir():
    default = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return _long(os.environ.get("DI_CACHE_DIR") or default / "traced-template-fill") / "pdf-wheels-v2"


def activate_vendor():
    """Load the exact private wheels into this interpreter, preserving a pypdf-only kit."""
    if os.environ.get("DI_NO_VENDOR"):
        return False
    if "activated" in _cache:
        return _cache["activated"]
    full, packages = _vendor_packages()
    mode = delivery_mode()
    if mode == "full" and not full:
        from .common import DIError
        raise DIError("套装缺少匹配的 PDF 原生组件，请恢复离线套装。")
    cache = pdf_cache_dir()
    paths = []
    sys.dont_write_bytecode = True
    try:
        for folder, spec in packages:
            paths.append(_unpack(folder / spec[0], spec, cache))
    except PermissionError as exc:
        from .common import DIError
        where = fs.plain(exc.filename) if exc.filename else fs.plain(cache)
        raise DIError("当前账户无法读写 PDF 组件所需的 %s（%s）。请修复该位置的访问权限，或将 DI_CACHE_DIR 设为"
                      "当前账户可读写的本地目录后重试；离线套装本身不需要恢复。" % (where, exc.strerror or exc)) from exc
    except WheelCacheError as exc:
        from .common import DIError
        raise DIError(str(exc)) from exc
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        if mode in ("full", "lite"):
            from .common import DIError
            raise DIError("套装的 PDF 组件未通过校验，请恢复离线套装：" + str(exc)) from exc
        _note("内置 PDF 依赖不可用：" + str(exc))
        return False
    sys.path[:0] = [p for p in paths if p not in sys.path]
    importlib.invalidate_caches()
    _cache["activated"] = True
    return True


def use_pypdf():
    activate_vendor()
    try:
        import pypdf
        return pypdf
    except ImportError as exc:
        _note("没有可用的 pypdf：" + str(exc))
        return None


def _parser_signature():
    if "parser_signature" not in _cache:
        if not os.environ.get("DI_NO_VENDOR"):
            full, packages = _vendor_packages()
            if full:
                # A lookup reads only an existing JSON model. Actual parsing still
                # authenticates all wheels and every extracted file in activate_vendor.
                try:
                    present = all(fs.stat(folder / spec[0]).st_size == spec[1] for folder, spec in packages)
                except OSError:
                    present = False
                if present:
                    pins = ' '.join(sorted(spec[2] for _, spec in packages)).encode('ascii')
                    signature = 'pinned-' + hashlib.sha256(pins).hexdigest()
                    _cache["parser_signature"] = signature
                    return signature
        activate_vendor()
        versions = []
        for name in ("pdfplumber", "pdfminer.six", "pypdfium2", "pypdf", "Pillow"):
            try:
                version = importlib.metadata.version(name)
            except importlib.metadata.PackageNotFoundError:
                version = "none"
            versions.append(name + "=" + version)
        _cache["parser_signature"] = ",".join(versions)
    return _cache["parser_signature"]


def parsed_signature(options, backend):
    # A transient verification failure can fall back to system libraries. Revisit
    # that parse after repair instead of publishing it as a pinned-reader result.
    if options['pinned_reader'] and (not _cache.get('activated') or backend != 'pdfplumber'):
        return None
    return options['signature']


def _probe_ocr(options):
    from PIL import Image, ImageDraw
    from .pdf_ocr import recognize_image

    def sample_text(image):
        return "".join("".join(line["text"].split()) for line in recognize_image(image, options)).upper()

    path = _ROOT / "assets/offline-ocr.png"
    if fs.is_file(path) or fs.is_dir(_ROOT / "runtime/python"):
        with Image.open(fs.storage(path)) as image:
            sample = sample_text(image)
        if "中文离线识别" not in sample or "OFFLINEDOCUMENT2026" not in sample:
            raise ValueError("中英文样张识别失败")
        return "中英文样张自测通过。"
    # A source install has no sample artwork or guaranteed local Chinese font.
    with Image.new("L", (280, 55), 255) as image:
        ImageDraw.Draw(image).text((8, 8), "OFFLINE DOCUMENT 2026", fill=0)
        with image.resize((840, 165)) as scan:
            if "OFFLINEDOCUMENT2026" not in sample_text(scan):
                raise ValueError("英文样张识别失败")
    return "中英文模型摘要已核对，英文样张自测通过。"


def ocr_hint(probe=False):
    tag = platform_tag()
    override = os.environ.get("DI_TESSERACT")
    executable = _long(override or _ROOT / "runtime/ocr" / ("tesseract.exe" if os.name == "nt" else "tesseract"))
    models = _long(os.environ.get("TESSDATA_PREFIX") or _ROOT / "runtime/tessdata")
    res = {"available": False, "engine": None, "executable": str(executable), "tessdata": str(models),
           "language": OCR_LANGUAGE, "hint": "缺少本地 Tesseract 或语言数据。"}
    signature = "missing"
    if os.environ.get("DI_OCR", "").strip().lower() == "off":
        signature, res["hint"] = "off", "DI_OCR=off 已关闭扫描页识别。"
    else:
        try:
            manifest = json.loads(fs.read_text(_pin_file("ocr.lock.json"), encoding="utf-8"))
            if override:
                tesseract_path(override)
                engine = sha256_of(executable)
            else:
                pin = manifest["binaries"][tag]
                if not is_good(executable, pin["size"], pin["sha256"]):
                    raise ValueError("本地 OCR 程序缺失或 SHA256 校验失败")
                engine = pin["sha256"]
            fingerprints = [engine]
            for language in OCR_LANGUAGE.split("+"):
                name = language + ".traineddata"
                pin = manifest["models"][name]
                if not is_good(models / name, pin["size"], pin["sha256"]):
                    raise ValueError("语言数据缺失或 SHA256 校验失败：" + name)
                fingerprints.append(pin["sha256"])
            signature = ":".join(fingerprints)
            res.update(available=True, engine="Tesseract", hint="本地 Tesseract 简体中文和英文识别。")
            if probe:
                activate_vendor()
                res["hint"] += _probe_ocr(res)
        except (OSError, ValueError, KeyError, ImportError, RuntimeError) as exc:
            res.update(available=False, engine=None, hint=str(exc))
    parser = _parser_signature()
    res["pinned_reader"] = parser.startswith('pinned-')
    from .pdf_ocr import ocr_workers, scan_policy
    res["scan_policy"] = scan_policy()
    res["workers"] = ocr_workers()          # not part of the signature: results do not depend on it
    res["ocr_identity"] = signature
    res["dpi"] = OCR_DPI
    res["signature"] = "pdf-ocr-v5:%s:%s:%s:%s:%s" % (
        parser, OCR_LANGUAGE, OCR_DPI, signature, json.dumps(res["scan_policy"], sort_keys=True))
    return res
