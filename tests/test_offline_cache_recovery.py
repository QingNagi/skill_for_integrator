"""Exercise offline wheel restoration and Windows installation path handling without downloads."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import hashlib
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "traced-template-fill/scripts"))
sys.path.insert(0, str(REPO / "tools/offline"))
import cmd_install
from dilib import _bootstrap as bootstrap, fs, runtime_maintenance


class WheelRecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.wheel = Path(tmp.name) / "example-1.0.whl"
        self.cache = Path(tmp.name) / "pdf-wheels-v2"
        self.body = b"example = 1\n"
        content_hash = base64.urlsafe_b64encode(hashlib.sha256(self.body).digest()).rstrip(b"=").decode()
        self.record = "example-1.0.dist-info/RECORD"
        with zipfile.ZipFile(self.wheel, "w") as archive:
            archive.writestr("example.py", self.body)
            archive.writestr(self.record, f"example.py,sha256={content_hash},{len(self.body)}\n{self.record},,\n")
        digest = hashlib.sha256(self.wheel.read_bytes()).hexdigest()
        self.spec = self.wheel.name, self.wheel.stat().st_size, digest, None
        self.dest = self.cache / digest

    def unpack(self):
        return Path(bootstrap._unpack(self.wheel, self.spec, self.cache))

    def test_concurrent_restore_quarantines_one_copy_and_preserves_good_warm_cache(self):
        self.assertEqual(self.unpack(), self.dest)
        (self.dest / self.record).unlink()
        (self.dest / "extra.py").write_text("old")
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(lambda _: self.unpack(), range(4))), [self.dest] * 4)
        self.assertFalse((self.dest / "extra.py").exists())
        self.assertEqual((self.dest / "example.py").read_bytes(), self.body)
        stale, = self.cache.glob("*.stale-*")
        self.assertEqual((stale / "extra.py").read_text(), "old")
        with patch.object(bootstrap, "_wheel_writer", side_effect=AssertionError("warm cache tried to write")):
            self.assertEqual(self.unpack(), self.dest)

    def test_unverified_wheel_never_moves_cache(self):
        self.unpack()
        (self.dest / "example.py").write_text("stale")
        self.wheel.write_bytes(b"X" * self.spec[1])
        with self.assertRaisesRegex(ValueError, "轮子校验失败"):
            self.unpack()
        self.assertEqual((self.dest / "example.py").read_text(), "stale")
        self.assertFalse(list(self.cache.glob("*.stale-*")))

    def test_denied_cache_read_never_quarantines_it(self):
        self.unpack()
        denied = PermissionError(13, "Permission denied", str(self.dest))
        with patch.object(fs, "walk", side_effect=denied), self.assertRaises(PermissionError):
            self.unpack()
        self.assertFalse(list(self.cache.glob("*.stale-*")))

    @unittest.skipUnless(os.name == "nt", "Windows file sharing")
    def test_locked_cache_reports_recovery_location_and_preserves_tree(self):
        import _winapi
        self.unpack()
        extra = self.dest / "extra.pyd"
        extra.write_bytes(b"held")
        handle = _winapi.CreateFile(str(extra), _winapi.GENERIC_READ, 1, 0, 3, 0, 0)
        try:
            with self.assertRaisesRegex(bootstrap.WheelCacheError, "关闭占用程序.*DI_CACHE_DIR") as caught:
                self.unpack()
            self.assertIn(str(self.dest), str(caught.exception))
            self.assertRegex(str(caught.exception), r"\[WinError \d+\]")
            self.assertTrue(extra.is_file())
            self.assertFalse(list(self.cache.glob("*.stale-*")))
        finally:
            _winapi.CloseHandle(handle)
        self.assertEqual(self.unpack(), self.dest)

    @unittest.skipIf(os.name == "nt", "POSIX private directory mode")
    def test_private_posix_stage_and_cache(self):
        self.unpack()
        self.assertEqual(stat.S_IMODE(self.cache.stat().st_mode), 0o700)
        with fs.temporary_directory(dir=self.cache) as directory:
            self.assertEqual(stat.S_IMODE(os.stat(directory).st_mode), 0o700)
        with cmd_install.staging_directory(self.cache) as stage:
            self.assertEqual(stat.S_IMODE(stage.stat().st_mode), 0o700)


class PayloadDigestTests(unittest.TestCase):
    def test_install_checks_bytes_beyond_the_first_megabyte(self):
        with tempfile.TemporaryDirectory() as folder:
            payload = Path(folder) / "payload.zip"
            with zipfile.ZipFile(payload, "w") as archive:
                archive.writestr("traced-template-fill/SKILL.md", b"x" * (1024 * 1024))
            data = payload.read_bytes()
            incomplete_digest = hashlib.sha256(data[:1024 * 1024]).hexdigest()
            target = Path(folder) / "offline" / incomplete_digest[:24]
            with patch.object(cmd_install, "install_lock", return_value=nullcontext()):
                with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                    cmd_install.install(payload, target, incomplete_digest, ["SKILL.md"])
            self.assertFalse(target.exists())


@unittest.skipUnless(os.name == "nt", "Windows 8.3 path aliases")
class WindowsShortPathTests(unittest.TestCase):
    def test_install_through_real_short_path(self):
        import ctypes
        with tempfile.TemporaryDirectory(prefix="ttf-offline-long-path-") as folder:
            long_path = Path(folder).resolve()
            buffer = ctypes.create_unicode_buffer(32768)
            n = ctypes.windll.kernel32.GetShortPathNameW(str(long_path), buffer, len(buffer))
            self.assertTrue(0 < n < len(buffer))
            short_path = Path(buffer.value)
            self.assertTrue(short_path.samefile(long_path))
            if short_path == long_path:
                if os.environ.get("TTF_REQUIRE_SHORT_PATH") == "1":
                    self.fail("TEMP must provide a real 8.3 alias for this CI job")
                self.skipTest("This volume does not provide 8.3 aliases")
            payload = long_path / "payload.zip"
            required = ["SKILL.md", "scripts/di.py", "config/rules/learned.json"]
            with zipfile.ZipFile(payload, "w") as archive:
                for name in required:
                    archive.writestr("traced-template-fill/" + name, "test")
            digest = hashlib.sha256(payload.read_bytes()).hexdigest()
            target = short_path / "offline" / digest[:24]

            def check_runtime(args, **kwargs):
                if str(args[-4]).endswith("runtime_maintenance.py"):
                    runtime_maintenance.record_install(*args[-3:])

            with patch.object(cmd_install.subprocess, "run", side_effect=check_runtime):
                cmd_install.install(payload, target, digest, required)
            canonical_target = long_path / "offline" / digest[:24]
            self.assertEqual(runtime_maintenance._receipt(canonical_target)["target"], str(canonical_target))
            with patch.object(cmd_install.subprocess, "run", side_effect=AssertionError("warm install extracted")):
                cmd_install.install(payload, canonical_target, digest, required)


if __name__ == "__main__":
    unittest.main()
