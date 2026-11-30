"""Read DACL inheritance at known Windows installation and job-cache paths."""
import os
import stat
from pathlib import Path

from . import _bootstrap, fs, runtime_maintenance


def dacl_protected(path):
    """Read SE_DACL_PROTECTED. Reading the DACL requires READ_CONTROL."""
    import ctypes
    from ctypes import wintypes

    security = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.c_void_p
    pointer_out = ctypes.POINTER(pointer)
    security.GetNamedSecurityInfoW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, pointer_out, pointer_out,
        pointer_out, pointer_out, pointer_out,
    ]
    security.GetNamedSecurityInfoW.restype = wintypes.DWORD
    security.GetSecurityDescriptorControl.argtypes = [
        pointer, ctypes.POINTER(wintypes.WORD), ctypes.POINTER(wintypes.DWORD),
    ]
    security.GetSecurityDescriptorControl.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [pointer]
    kernel.LocalFree.restype = pointer
    descriptor = pointer()
    # SE_FILE_OBJECT and DACL_SECURITY_INFORMATION. Windows owns the allocation.
    status = security.GetNamedSecurityInfoW(str(fs.storage(path)), 1, 4, None, None, None,
                                            None, ctypes.byref(descriptor))
    if status:
        raise ctypes.WinError(status)
    try:
        control = wintypes.WORD()
        revision = wintypes.DWORD()
        if not security.GetSecurityDescriptorControl(descriptor, ctypes.byref(control), ctypes.byref(revision)):
            raise ctypes.WinError(ctypes.get_last_error())
        return bool(control.value & 0x1000)
    finally:
        kernel.LocalFree(descriptor)


def directory_lines(project_cache=None):
    if os.name != "nt":
        return ["DACL 继承检查仅适用于 Windows。"] if project_cache is not None else []
    skill = runtime_maintenance.ROOT
    pdf = _bootstrap.pdf_cache_dir()
    locations = [
        ("离线运行时缓存", runtime_maintenance.configured_cache()),
        ("当前技能安装", skill), ("配套 Python", skill / "runtime" / "python"),
        ("PDF 缓存上级", pdf.parent), ("PDF 组件缓存", pdf),
    ]
    if project_cache is not None:
        project = Path(project_cache)
        locations.append(("项目缓存", project))
        locations.extend(("项目缓存/" + name, project / name) for name in ("models", "media", "conv", "ocr"))
    lines = ["Windows 目录权限（DACL 继承）"]
    protected = False
    for name, path in locations:
        try:
            if not stat.S_ISDIR(fs.stat(path).st_mode):
                state = "此位置是文件，请核对目录路径"
            elif dacl_protected(path):
                state = "继承已禁用（DACL 受保护）"
                protected = True
            else:
                state = "允许继承"
        except FileNotFoundError:
            state = "路径不存在"
        except PermissionError:
            state = "无权读取目录权限，请确认当前宿主具有遍历目录和读取权限描述符的权限"
        except OSError as exc:
            state = "读取失败（%s）" % fs.error_message(exc)
        lines.append("  %s  %s  %s" % (name, fs.plain(fs.storage(path)), state))
    if protected:
        lines.append("如遇访问拒绝，请先核对父目录授予宿主的权限。对应该继承的专用缓存，可用 "
                     "icacls \"目录\" /inheritance:e 恢复继承。也可用 DI_RUNTIME_DIR、DI_CACHE_DIR "
                     "或任务 --out 指向新的可写目录。")
    return lines
