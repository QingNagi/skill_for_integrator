"""Windows DACL observations using disposable NTFS directories."""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import test_selfcheck  # use the same source import path as the other CLI tests
from dilib import cli, windows_acl


@contextlib.contextmanager
def restricted_reader():
    """Use an unprivileged thread token that also needs access for Restricted Code."""
    import ctypes
    from ctypes import wintypes

    class SidAndAttributes(ctypes.Structure):
        _fields_ = [("sid", ctypes.c_void_p), ("attributes", wintypes.DWORD)]

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    handle_out = ctypes.POINTER(wintypes.HANDLE)
    sid_list = ctypes.POINTER(SidAndAttributes)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, handle_out]
    advapi.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    advapi.CreateRestrictedToken.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, sid_list, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, sid_list, handle_out,
    ]
    advapi.ImpersonateLoggedOnUser.argtypes = [wintypes.HANDLE]
    advapi.RevertToSelf.argtypes = []

    def checked(success):
        if not success:
            raise ctypes.WinError(ctypes.get_last_error())

    original, restricted = wintypes.HANDLE(), wintypes.HANDLE()
    sid = ctypes.c_void_p()
    with contextlib.ExitStack() as cleanup:
        # TOKEN_DUPLICATE | TOKEN_QUERY. Only the test thread adopts the resulting token.
        checked(advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x000A, ctypes.byref(original)))
        cleanup.callback(kernel.CloseHandle, original)
        checked(advapi.ConvertStringSidToSidW("S-1-5-12", ctypes.byref(sid)))
        cleanup.callback(kernel.LocalFree, sid)
        restricting_sid = SidAndAttributes(sid, 0)
        # DISABLE_MAX_PRIVILEGE removes privileges other than traverse checking.
        checked(advapi.CreateRestrictedToken(original, 1, 0, None, 0, None, 1,
                                             ctypes.byref(restricting_sid), ctypes.byref(restricted)))
        cleanup.callback(kernel.CloseHandle, restricted)
        checked(advapi.ImpersonateLoggedOnUser(restricted))
        cleanup.callback(lambda: checked(advapi.RevertToSelf()))
        yield


@unittest.skipUnless(os.name == "nt", "requires Windows DACLs")
class DoctorAclTests(unittest.TestCase):
    def test_real_project_cache_inherited_protected_denied_and_missing(self):
        with tempfile.TemporaryDirectory() as workspace:
            project = Path(workspace) / "项目缓存"
            project.mkdir()
            models, media, denied = (project / name for name in ("models", "media", "ocr"))
            for path in (models, media, denied):
                path.mkdir()
            hidden = media / "unrelated"
            hidden.mkdir()
            runtime = Path(workspace) / "offline-runtime"
            pdf = Path(workspace) / "pdf-cache"
            # Each access must pass for the caller and the additional Restricted Code SID.
            subprocess.run(["icacls", workspace, "/grant", "*S-1-5-11:(OI)(CI)(RX)", "*S-1-5-12:(OI)(CI)(RX)"],
                           check=True, capture_output=True)
            subprocess.run(["icacls", str(media), "/inheritance:d"], check=True, capture_output=True)
            try:
                subprocess.run(["icacls", str(denied), "/deny", "*S-1-5-12:(RC)", "*S-1-3-4:(RC)"],
                               check=True, capture_output=True)
                # Load the Windows security provider before restricting the thread's filesystem access.
                self.assertFalse(windows_acl.dacl_protected(models))
                output = io.StringIO()
                with patch.dict(os.environ, {"DI_RUNTIME_DIR": str(runtime), "DI_CACHE_DIR": str(pdf)}), \
                        patch("dilib.selfcheck.environment_lines", side_effect=AssertionError("active probe")), \
                        contextlib.redirect_stdout(output), restricted_reader():
                    self.assertFalse(windows_acl.dacl_protected(models))
                    self.assertTrue(windows_acl.dacl_protected(media))
                    with self.assertRaises(PermissionError) as denied_read:
                        windows_acl.dacl_protected(denied)
                    self.assertEqual(denied_read.exception.winerror, 5)
                    self.assertEqual(0, cli.main(["doctor", "--project-cache", str(project)]))
                message = output.getvalue()
                for path, state in ((models, "允许继承"), (media, "继承已禁用"), (denied, "无权读取目录权限"),
                                    (project / "conv", "路径不存在"), (runtime, "路径不存在"),
                                    (pdf / "pdf-wheels-v2", "路径不存在")):
                    self.assertIn("%s  %s" % (path, state), message)
                self.assertIn("icacls", message)
                self.assertNotIn(str(hidden), message)
                self.assertFalse((project / "conv").exists())
                self.assertFalse(runtime.exists())
                self.assertFalse(pdf.exists())
            finally:
                denied.rmdir()

    def test_default_doctor_reports_install_and_caches_before_environment_probes(self):
        output = io.StringIO()
        with patch("dilib.selfcheck.environment_lines", return_value=["DEPENDENCY PROBE"]), \
                contextlib.redirect_stdout(output):
            self.assertEqual(0, cli.main(["doctor"]))
        text = output.getvalue()
        for label in ("当前技能安装", "离线运行时缓存", "PDF 组件缓存"):
            self.assertGreater(text.index("DEPENDENCY PROBE"), text.index(label))
        self.assertNotIn("项目缓存/", text)


class DoctorAclArguments(unittest.TestCase):
    def test_project_cache_is_a_separate_read_only_command(self):
        for arguments in (["--prune", "--apply"], ["--selfcheck", "sample.xlsx"]):
            with self.subTest(arguments=arguments), contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertEqual(2, cli.main(["doctor", "--project-cache", "project", *arguments]))
                self.assertIn("请单独运行", output.getvalue())

    @unittest.skipIf(os.name == "nt", "covers platform without Windows ACL")
    def test_explicit_request_on_other_platform_reports_not_applicable(self):
        self.assertEqual([], windows_acl.directory_lines())
        self.assertIn("仅适用于 Windows", windows_acl.directory_lines("project")[0])
