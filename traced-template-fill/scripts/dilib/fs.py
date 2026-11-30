"""Filesystem boundary. Persist ordinary paths and adapt them only at the I/O call."""
import builtins
from contextlib import contextmanager
import copy
import errno
import glob as _glob
import os
from pathlib import Path
import secrets
import shutil
import stat as _stat
import tempfile
import zipfile


# CPython 3.13+ turns mkdir mode 0o700 on Windows into a protected DACL for SYSTEM, Administrators and the
# owner only. It drops inherited grants such as an AppContainer's or a shared project folder's. Windows
# directories therefore always inherit their parent's ACL; POSIX keeps private 0o700 directories.
_DIR_MODE = 0o777 if os.name == "nt" else 0o700
_PREFIX = "\\\\?\\"
_UNC_PREFIX = _PREFIX + "UNC\\"


def plain(path):
    value = os.fsdecode(path)
    if os.name == "nt":
        if value.upper().startswith(_UNC_PREFIX):
            return "\\\\" + value[len(_UNC_PREFIX):]
        if value.startswith(_PREFIX) and value[5:6] == ":":
            return value[len(_PREFIX):]
    return value


def storage(path):
    value = os.path.abspath(path)
    if os.name == "nt" and not value.startswith((_PREFIX, "\\\\.\\")):
        value = _UNC_PREFIX + value[2:] if value.startswith("\\\\") else _PREFIX + value
    return Path(value)


def resolve(path, strict=False):
    return Path(plain(storage(path).resolve(strict=strict)))


def error_message(exc):
    shown = copy.copy(exc)
    if getattr(exc, "winerror", None) is not None:
        # Copying an OSError can drop the native code while retaining its localized message.
        shown.winerror = exc.winerror
    if isinstance(exc.filename, (str, bytes, os.PathLike)):
        shown.filename = plain(exc.filename)
    if isinstance(exc.filename2, (str, bytes, os.PathLike)):
        shown.filename2 = plain(exc.filename2)
    if exc.errno == errno.ENAMETOOLONG or getattr(exc, "winerror", None) == 206:
        return "路径或单个文件名超过目标文件系统上限。%s" % shown
    return str(shown)


def open(path, *args, **kwargs):
    if not isinstance(path, int) and path != os.devnull:
        path = storage(path)
    return builtins.open(path, *args, **kwargs)


def raw_open(path, flags, mode=0o600):
    return os.open(storage(path), flags, mode)


def zip_open(path_or_stream, *args, **kwargs):
    if isinstance(path_or_stream, (str, os.PathLike)):
        path_or_stream = storage(path_or_stream)
    return zipfile.ZipFile(path_or_stream, *args, **kwargs)


def exists(path):
    return storage(path).exists()


def is_file(path):
    return storage(path).is_file()


def is_dir(path):
    return storage(path).is_dir()


def is_symlink(path):
    return storage(path).is_symlink()


def stat(path):
    return storage(path).stat()


def lstat(path):
    return storage(path).lstat()


def statvfs(path):
    return os.statvfs(storage(path))


def read_bytes(path):
    return storage(path).read_bytes()


def read_text(path, *args, **kwargs):
    return storage(path).read_text(*args, **kwargs)


def write_bytes(path, data):
    return storage(path).write_bytes(data)


def write_text(path, data, *args, **kwargs):
    return storage(path).write_text(data, *args, **kwargs)


def makedirs(path, mode=_DIR_MODE, exist_ok=False):
    mkdir(path, mode, parents=True, exist_ok=exist_ok)


def mkdir(path, mode=_DIR_MODE, *, parents=False, exist_ok=False):
    storage(path).mkdir(mode=_DIR_MODE if os.name == "nt" else mode, parents=parents, exist_ok=exist_ok)


def touch(path, mode=0o600, exist_ok=True):
    storage(path).touch(mode=mode, exist_ok=exist_ok)


def unlink(path, *, missing_ok=False):
    storage(path).unlink(missing_ok=missing_ok)


def replace(src, dst):
    os.replace(storage(src), storage(dst))


def rename(src, dst):
    os.rename(storage(src), storage(dst))


def copyfile(src, dst):
    shutil.copyfile(storage(src), storage(dst))


def copy2(src, dst):
    shutil.copy2(storage(src), storage(dst))


def rmtree(path, **kwargs):
    shutil.rmtree(storage(path), **kwargs)


def rmdir(path):
    storage(path).rmdir()


def readlink(path):
    return os.readlink(storage(path))


def disk_usage(path):
    return shutil.disk_usage(storage(path))


def listdir(path):
    return os.listdir(storage(path))


def iterdir(path):
    for child in storage(path).iterdir():
        yield Path(plain(child))


def walk(path, **kwargs):
    for folder, directories, files in os.walk(storage(path), **kwargs):
        yield plain(folder), directories, files


def glob(pattern, *, recursive=False):
    parts = Path(os.path.abspath(plain(pattern))).parts
    index = next((i for i, part in enumerate(parts[1:], 1)
                  if _glob.has_magic(part) and (i == len(parts) - 1 or not is_dir(Path(*parts[:i + 1])))), len(parts))
    if index == len(parts):
        path = Path(*parts)
        return [str(path)] if exists(path) else []
    base = Path(*parts[:index])
    mask = os.path.join(*parts[index:])
    return [str(base / item) for item in _glob.glob(mask, root_dir=storage(base), recursive=recursive)]


def glob_in(directory, pattern):
    """Match a relative pattern below a literal directory, including brackets in its name."""
    base = Path(os.path.abspath(plain(directory)))
    return [str(base / item) for item in _glob.glob(pattern, root_dir=storage(base))]


def mkdtemp(*, dir=None, prefix="tmp", suffix=""):
    location = storage(tempfile.gettempdir() if dir is None else dir)
    if os.name != "nt":
        return plain(tempfile.mkdtemp(dir=location, prefix=prefix, suffix=suffix))
    # tempfile.mkdtemp passes 0o700 (see _DIR_MODE); create the unique name here so the ACL is inherited.
    for _ in range(100):
        path = location / (("tmp" if prefix is None else prefix) + secrets.token_hex(8) + (suffix or ""))
        try:
            os.mkdir(path, _DIR_MODE)
        except FileExistsError:
            continue
        return plain(path)
    raise FileExistsError("无法在 %s 创建唯一的临时目录" % plain(location))


@contextmanager
def temporary_directory(*, dir=None, prefix="tmp", suffix="", ignore_cleanup_errors=False, delete=True):
    if os.name != "nt" and delete:
        with tempfile.TemporaryDirectory(dir=None if dir is None else storage(dir), prefix=prefix, suffix=suffix,
                                         ignore_cleanup_errors=ignore_cleanup_errors) as folder:
            yield plain(folder)
        return
    folder = mkdtemp(dir=dir, prefix=prefix, suffix=suffix)

    def writable_retry(remove, target, error):
        try:
            # Change only a read-only direct file on which deletion failed. ACL/sharing failures
            # need the caller's attention, and the target of a link may be outside our directory.
            if not isinstance(error[1], PermissionError) or remove not in (os.unlink, os.rmdir):
                raise error[1]
            flags = os.lstat(target).st_file_attributes
            if flags & _stat.FILE_ATTRIBUTE_REPARSE_POINT or not flags & _stat.FILE_ATTRIBUTE_READONLY:
                raise error[1]
            os.chmod(target, _stat.S_IREAD | _stat.S_IWRITE)
            remove(target)
        except OSError:
            if not ignore_cleanup_errors:
                raise
    try:
        yield folder
    finally:
        if delete:
            shutil.rmtree(storage(folder), onerror=writable_retry)


def named_temporary_file(*args, dir=None, **kwargs):
    location = None if dir is None else storage(dir)
    return tempfile.NamedTemporaryFile(*args, dir=location, **kwargs)
