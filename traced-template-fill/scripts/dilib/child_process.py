"""Environment needed by local Office, OCR and draft workers."""
import os
import subprocess
from pathlib import Path
from . import fs


_PLATFORM = (
    "SystemRoot", "WINDIR", "SystemDrive", "OS", "ComSpec", "PATHEXT", "ProgramData", "ALLUSERSPROFILE",
    "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "CommonProgramFiles", "CommonProgramFiles(x86)",
    "CommonProgramW6432", "PROCESSOR_ARCHITECTURE", "PROCESSOR_ARCHITEW6432", "NUMBER_OF_PROCESSORS",
    "COMPUTERNAME", "USERNAME", "USERDOMAIN", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA",
    "LOCALAPPDATA", "PUBLIC", "SESSIONNAME", "HOME", "USER", "LOGNAME", "TMPDIR", "TEMP", "TMP",
    "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "LC_MESSAGES", "LC_NUMERIC", "LC_TIME", "LC_COLLATE",
    "LC_MONETARY", "LC_PAPER", "LC_NAME", "LC_ADDRESS", "LC_TELEPHONE", "LC_MEASUREMENT",
    "LC_IDENTIFICATION", "TZ", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS",
    "XDG_RUNTIME_DIR", "XDG_DATA_DIRS", "XDG_DATA_HOME", "XDG_CONFIG_DIRS", "XDG_CONFIG_HOME",
    "XDG_CACHE_HOME", "FONTCONFIG_PATH", "FONTCONFIG_FILE",
)
_OCR = ("TESSDATA_PREFIX", "OMP_THREAD_LIMIT", "OMP_NUM_THREADS")
_WORKER = (
    "DI_OFFICE", "DI_OFFICE_STAGE", "DI_SHORT_DIR", "DI_UTF8", "DI_USER_DATA_DIR", "DI_RUNTIME_DIR", "DI_CACHE_DIR", "DI_VENDOR_DIR",
    "DI_NO_VENDOR", "DI_TIMING", "DI_TESSERACT", "DI_OCR", "DI_OCR_MIXED_MIN_AREA",
    "DI_OCR_SPARSE_MIN_AREA", "DI_OCR_BODY_MARGIN", "DI_OCR_NATIVE_CHARS", "DI_OCR_WORKERS",
)


def program_directories():
    """Use absolute PATH entries, excluding aliases of the current project directory."""
    cwd = os.path.normcase(os.path.realpath(os.curdir))
    for entry in os.get_exec_path():
        path = entry.strip('"') if os.name == "nt" else entry
        if os.path.isabs(path) and os.path.normcase(os.path.realpath(path)) != cwd:
            yield path


def child_environment(*, scratch=None, worker=False, ocr=False, word_converter=False,
                      parallel_ocr=False, draft_ocr_workers=None):
    keys = _PLATFORM
    if word_converter:
        keys = ("SystemRoot", "WINDIR", "SystemDrive", "OS", "ComSpec", "ProgramFiles", "ProgramFiles(x86)",
                "CommonProgramFiles", "CommonProgramFiles(x86)", "USERPROFILE", "APPDATA", "LOCALAPPDATA")
    if worker or ocr:
        keys += _OCR
    if worker:
        keys += _WORKER
    env = {key: os.environ[key] for key in keys if key in os.environ}
    env["PATH"] = os.pathsep.join(program_directories())
    if word_converter:
        env["PATH"] = str(Path(env["SystemRoot"]) / "System32") if env.get("SystemRoot") else ""
    if scratch is not None:
        env.update(TEMP=scratch, TMP=scratch, TMPDIR=scratch)
    if ocr and parallel_ocr:
        env.setdefault("OMP_THREAD_LIMIT", "1")
    if worker and draft_ocr_workers is not None:
        env.setdefault("DI_OCR_WORKERS", str(draft_ocr_workers))
    return env


def tesseract_path(value):
    path = Path(value)
    name = "tesseract.exe" if os.name == "nt" else "tesseract"
    if (not path.is_absolute() or os.path.normcase(path.name) != name
            or not fs.is_file(path) or not os.access(path, os.X_OK)):
        raise ValueError("请指定本地 Tesseract 可执行文件的绝对路径（%s）" % name)
    return str(path)


def run_child(command, *, timeout, cwd=None, scratch=None, worker=False, ocr=False,
              word_converter=False, input_bytes=None, parallel_ocr=False, draft_ocr_workers=None):
    """Run an argument vector through the restricted environment appropriate to its role."""
    if not isinstance(command, (list, tuple)) or not command:
        raise ValueError("A nonempty argument vector is required")
    # Windows can implicitly start CMD for a batch script even with shell=False.
    if os.name == "nt" and Path(command[0]).suffix.casefold() in {".bat", ".cmd"}:
        raise ValueError("A native executable is required for Windows child processes")
    return subprocess.run(command, shell=False, timeout=timeout, cwd=cwd,
                          env=child_environment(scratch=scratch, worker=worker, ocr=ocr,
                                                word_converter=word_converter, parallel_ocr=parallel_ocr,
                                                draft_ocr_workers=draft_ocr_workers),
                          stdin=subprocess.DEVNULL if input_bytes is None else None, input=input_bytes,
                          stdout=subprocess.DEVNULL if word_converter else subprocess.PIPE,
                          stderr=subprocess.DEVNULL if word_converter else subprocess.PIPE,
                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
