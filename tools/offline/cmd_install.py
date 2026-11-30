"""Install the verified Windows payload for run.cmd, sharing the PowerShell install lock."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import secrets
import shutil
import subprocess
import sys
import time
import zipfile
from contextlib import contextmanager


def io_path(path):
    """Mirror dilib.fs.storage before the verified skill is unpacked and importable."""
    full = os.path.abspath(path)
    if os.name == "nt" and not full.startswith(("\\\\?\\", "\\\\.\\")):
        full = "\\\\?\\UNC\\" + full[2:] if full.startswith("\\\\") else "\\\\?\\" + full
    return Path(full)


@contextmanager
def install_lock(parent):
    import _winapi
    lock = str(io_path(parent / ".traced-template-fill.install.lock"))
    while True:
        try:
            # No share mode, OPEN_ALWAYS. Windows releases the handle if an installer stops.
            handle = _winapi.CreateFile(lock, _winapi.GENERIC_WRITE, 0, 0, 4, 0, 0)
            break
        except OSError as exc:
            if exc.winerror not in (32, 33):
                raise
            time.sleep(0.2)
    try:
        yield
    finally:
        _winapi.CloseHandle(handle)


@contextmanager
def staging_directory(parent):
    """A fresh stage below the cache. tempfile asks for mode 0o700, which CPython 3.13+ turns into a
    protected Windows DACL; the published runtime would keep that ACL instead of the cache's."""
    for _ in range(100):
        stage = parent / (".di-" + secrets.token_hex(6))
        try:
            if os.name == "nt":
                io_path(stage).mkdir()
            else:
                stage.mkdir(mode=0o700)
            break
        except FileExistsError:
            continue
    else:
        raise FileExistsError("Cannot create a staging directory in " + str(parent))
    try:
        yield stage
    finally:
        shutil.rmtree(io_path(stage), ignore_errors=True)


def missing(root, files):
    base = io_path(root)
    return [name for name in files if not (base / name).is_file() or not (base / name).stat().st_size]


def publish_stage(stage, target, digest, required):
    # A just-exited scanner or subprocess can temporarily hold a file below stage.
    for attempt in range(8):
        try:
            stage.rename(target)
            return
        except OSError as exc:
            if target.exists():
                marker = target / ".offline-payload.sha256"
                if marker.is_file() and marker.read_text("ascii").strip() == digest and not missing(target, required):
                    return
                raise ValueError("A different or incomplete runtime was found at " + str(target)) from exc
            if getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            if attempt == 7:
                raise PermissionError("Cannot publish the verified runtime to %s. Check write permissions "
                                      "and close programs holding the staging directory." % target) from exc
            time.sleep(0.1 * (attempt + 1))


def install(payload, target, digest, required):
    parent = target.parent
    target_io = io_path(target)
    target_io.parent.mkdir(exist_ok=True, parents=True)
    with install_lock(parent):
        marker = ".offline-payload.sha256"
        if target_io.exists():
            if not (target_io / marker).is_file() or (target_io / marker).read_text("ascii").strip() != digest:
                raise ValueError("Existing installation does not match this payload: " + str(target))
            repair = missing(target, required)
            if not repair:
                return
        else:
            repair = None
        with staging_directory(parent) as temp:
            stage = Path(temp) / "skill"
            stage_io = io_path(stage)
            stage_io.mkdir()
            # Compare canonical member paths but pass the same user-selected spelling of stage
            # and target to the maintenance receipt, which also checks their parent relationship.
            root = stage_io.resolve(strict=True)
            with io_path(payload).open("rb") as stream:
                checksum = hashlib.sha256()
                while chunk := stream.read(1024 * 1024):
                    checksum.update(chunk)
                if checksum.hexdigest() != digest:
                    raise ValueError("SHA256 mismatch: " + str(payload))
                stream.seek(0)
                with zipfile.ZipFile(stream) as archive:
                    for entry in archive.infolist():
                        parts = PurePosixPath(entry.filename).parts
                        if not parts or parts[0] != "traced-template-fill" or len(parts) < 2 or ".." in parts:
                            raise ValueError("Invalid archive member: " + entry.filename)
                        path = root.joinpath(*parts[1:]).resolve()
                        if not path.is_relative_to(root):
                            raise ValueError("Archive member escaped the stage")
                        if entry.is_dir():
                            path.mkdir(parents=True, exist_ok=True)
                        else:
                            path.parent.mkdir(parents=True, exist_ok=True)
                            with archive.open(entry) as src, path.open("xb") as dst:
                                shutil.copyfileobj(src, dst)
            python = stage / "runtime/python/python.exe"
            paired = stage / "runtime/stage_skill.py"
            if io_path(paired).is_file():
                source = Path(__file__).resolve().parent.parent
                subprocess.run([python, "-I", "-B", paired, source, stage], check=True)
            if missing(stage, required):
                raise ValueError("Incomplete payload")
            env = os.environ.copy()
            for name in ("DI_OCR", "DI_NO_VENDOR"):
                env.pop(name, None)
            subprocess.run([python, "-B", "-X", "utf8", stage / "scripts/di.py", "--help"],
                           check=True, env=env, stdout=subprocess.DEVNULL)
            check_temp = Path(temp) / "selfcheck-temp"
            io_path(check_temp).mkdir()
            env.update(TEMP=str(check_temp), TMP=str(check_temp), TMPDIR=str(check_temp))
            subprocess.run([python, "-B", "-X", "utf8", stage / "scripts/offline_check.py"],
                           check=True, env=env, stdout=sys.stderr)
            if repair is None:
                subprocess.run([python, "-I", "-B", stage / "scripts/dilib/runtime_maintenance.py",
                                stage, target, digest], check=True)
                (stage_io / marker).write_text(digest + "\n", encoding="ascii")
                publish_stage(stage_io, target_io, digest, required)
            else:
                for name in repair:
                    path = target_io / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(stage_io / name, path)


if __name__ == "__main__":
    archive_path, destination, checksum, manifest = sys.argv[1:]
    install(Path(archive_path), Path(destination), checksum, io_path(manifest).read_text("utf-8").splitlines())
