"""1.4.1: launcher behaviour that can be checked anywhere, Windows runs where available, version check."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SKILL = REPO / "traced-template-fill"
sys.path.insert(0, str(REPO / "tools" / "ci"))
import check_version


class LauncherTextTests(unittest.TestCase):
    def read(self, rel):
        return (REPO / rel).read_bytes().decode("ascii")

    def test_source_launcher_search_order_and_version_floor(self):
        text = self.read("traced-template-fill/run.cmd")
        order = [text.index(marker) for marker in ("if defined DI_PYTHON goto explicit",
                                                    "$PATH:python.exe 2^>nul') do call :candidate \"%%~fP\" path",
                                                    "$PATH:py.exe 2^>nul') do call :candidate \"%%~fP\" py",
                                                    "$PATH:python.exe 2^>nul') do call :candidate \"%%~fP\" apps")]
        self.assertEqual(order, sorted(order))
        self.assertIn("DisableDelayedExpansion", text)
        self.assertNotRegex(text, r"(?im)^\s*for [^\n]*\bwhere(\.exe)?\s+python", "plain where also searches the CWD")
        floor = re.search(r"sys\.version_info >= \((\d+), (\d+)\)", text).groups()
        di = (SKILL / "scripts" / "di.py").read_text(encoding="utf-8")
        self.assertIn("MIN_PYTHON = (%s, %s)" % floor, di)

    def test_offline_launcher_uses_the_system_tar_and_names_each_failure(self):
        text = self.read("tools/offline/run.cmd")
        self.assertIn('set "tar=%system%\\tar.exe"', text)
        self.assertIn("Sysnative\\tar.exe", text)
        self.assertNotRegex(text, r'(?m)^\s*tar(\.exe)?\s', "PATH lookup could pick GNU tar from Git for Windows")
        for label in (":no_tar", ":no_cache"):
            self.assertIn(label, text)
        for step in ("copy", "hash", "checksum", "extract", "install"):
            self.assertIn('if "%step%"=="' + step + '" echo', text)

    def test_line_ending_rules(self):
        rules = (REPO / ".gitattributes").read_text(encoding="ascii")
        self.assertRegex(rules, r"(?m)^\*\.cmd\s+text eol=crlf$")
        self.assertRegex(rules, r"(?m)^\*\.sh\s+text eol=lf$")
        self.assertNotRegex(rules, r"(?m)^\*\s+text=auto")
        self.assertNotRegex(rules, r"(?m)^\*\.ps1")


@unittest.skipUnless(os.name == "nt", "cmd.exe")
class WindowsLauncherTests(unittest.TestCase):
    def run_cmd(self, path_dirs, cwd, extra=None):
        env = {k: v for k, v in os.environ.items() if k.upper() not in ("PATH", "DI_PYTHON")}
        env["PATH"] = os.pathsep.join(path_dirs + [os.path.join(os.environ["SystemRoot"], "System32")])
        env.update(extra or {})
        return subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe"), "/d", "/c",
                               str(SKILL / "run.cmd"), "doctor"], cwd=cwd, env=env, capture_output=True, timeout=120)

    def test_installer_stub_before_real_python_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "Microsoft" / "WindowsApps"
            stub.mkdir(parents=True)
            # Any program that rejects "-I -c ..." stands in for the Store installer stub.
            shutil.copy(Path(os.environ["SystemRoot"]) / "System32" / "where.exe", stub / "python.exe")
            result = self.run_cmd([str(stub), os.path.dirname(sys.executable)], tmp)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(os.path.normcase(sys.executable), os.path.normcase(result.stdout.decode("utf-8", "replace")))

    def test_explicit_and_missing_interpreters(self):
        with tempfile.TemporaryDirectory() as tmp:
            chosen = self.run_cmd([], tmp, {"DI_PYTHON": sys.executable})
            self.assertEqual(chosen.returncode, 0, chosen.stdout + chosen.stderr)
            wrong = self.run_cmd([], tmp, {"DI_PYTHON": str(Path(tmp) / "none.exe")})
            self.assertEqual(wrong.returncode, 1)
            self.assertIn(b"DI_PYTHON", wrong.stderr)
            missing = self.run_cmd([], tmp)
            if missing.returncode:                 # a py.exe in System32 would legitimately be found
                self.assertIn(b"python.org", missing.stderr)


class VersionCheckTests(unittest.TestCase):
    def make_tree(self, skill="1.4.1", package="1.4.1", changelog=("1.4.1", "1.4.0")):
        root = Path(self.tmp.name)
        (root / "traced-template-fill/scripts/dilib").mkdir(parents=True, exist_ok=True)
        (root / "traced-template-fill/SKILL.md").write_text(
            '---\nname: traced-template-fill\nmetadata:\n  version: "%s"\n---\n' % skill, encoding="utf-8")
        (root / "traced-template-fill/scripts/dilib/__init__.py").write_text('__version__ = "%s"\n' % package,
                                                                             encoding="utf-8")
        (root / "CHANGELOG.md").write_text("# 版本记录\n\n" + "".join("## %s · 2026-11-29\n\n- x\n\n" % v for v in changelog),
                                           encoding="utf-8")
        return root

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_consistent_release(self):
        self.assertEqual(check_version.check(self.make_tree(), tag="v1.4.1"), ("1.4.1", "1.4.0", []))

    def test_each_mismatch_is_reported(self):
        self.assertEqual(len(check_version.check(self.make_tree(package="1.4.0"))[2]), 1)
        self.assertEqual(len(check_version.check(self.make_tree(changelog=("1.4.0",)))[2]), 1)
        self.assertEqual(len(check_version.check(self.make_tree(), tag="v1.4.2")[2]), 1)

    def test_first_release_has_no_previous_version(self):
        self.assertEqual(check_version.check(self.make_tree(changelog=("1.4.1",)))[1], "")

    def test_repository_is_consistent(self):
        self.assertEqual(check_version.check()[2], [])


if __name__ == "__main__":
    unittest.main()
