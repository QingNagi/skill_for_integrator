"""Regression tests for the open issues reported against 1.4.3 (GitHub #1 to #7)."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "traced-template-fill" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from dilib import fs, office, stage  # noqa: E402
from dilib.common import DIError, decode_text  # noqa: E402

HAVE_OFFICE_LIBS = all(importlib.util.find_spec(name) for name in ("docx", "openpyxl"))
TASK = "已核对型号 QA7319、批号 B781，请填写两个样品的测试记录。"


def build_case(root, rows, header=("测试项", "工况", "单位"), sheet="QA7319_B781"):
    """Template, specification and one workbook for model QA7319 / batch B781 (issue #7 layout)."""
    from docx import Document
    from openpyxl import Workbook
    root.mkdir(parents=True)
    target, spec = Document(), Document()
    for doc, title in ((target, "电特性验证记录"), (spec, "电特性详细规范")):
        doc.add_heading("QA7319 " + title, 0)
        doc.add_paragraph("型号 QA7319  批号 B781")
    spec_table = spec.add_table(rows=1, cols=6)
    for cell, text in zip(spec_table.rows[0].cells, ["测试参数", "符号", "测试条件", "最小值", "最大值", "单位"]):
        cell.text = text
    fields, samples = ["测试参数", "测试条件", "最小值", "最大值", "单位"], ["11", "22"]
    table = target.add_table(rows=2, cols=len(fields) + len(samples))
    for i, title in enumerate(fields):
        table.cell(0, i).merge(table.cell(1, i)).text = title
    table.cell(0, len(fields)).merge(table.cell(0, len(fields) + len(samples) - 1)).text = "实测值"
    for i, sample in enumerate(samples, len(fields)):
        table.cell(1, i).text = sample + "#"
    for name, symbol in (("参考电压", "VREF"), ("保持电压", "VHOLD")):
        for cell, text in zip(spec_table.add_row().cells, [name, symbol, "中间电压", "1", "5", "V"]):
            cell.text = text
        table.add_row()
    target.save(root / "template.docx")
    spec.save(root / "spec.docx")
    book = Workbook()
    book.active.title = sheet
    book.active.append(list(header) + samples)
    for row in rows:
        book.active.append(row)
    book.save(root / (sheet + ".xlsx"))
    (root / "task.txt").write_text(TASK + "\n", encoding="utf-8")
    return root / (sheet + ".xlsx")


def cli(cwd, *args):
    env = dict(os.environ, DI_UTF8="1", DI_OCR="off")
    run = subprocess.run([sys.executable, "-B", str(SCRIPTS / "di.py"), *map(str, args)], cwd=cwd,
                         capture_output=True, env=env, timeout=300)
    return json.loads(run.stdout.decode("utf-8").strip().splitlines()[-1])


SINGLE = [["VREF_Vnorm", "中间电压", "V", 1.23, 2.56], ["VHOLD_Vnorm", "中间电压", "V", 3.2, 4.3]]


@unittest.skipUnless(HAVE_OFFICE_LIBS, "fixture generators")
class ConditionQuestionTests(unittest.TestCase):
    """#7: one suffix kind is not a choice between conditions; real alternatives still ask."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_case(self, name, rows, **kwargs):
        book = build_case(self.root / name, rows, **kwargs)
        return cli(book.parent, "run", "--draft", "--json", "-t", "template.docx", "-s", "spec.docx",
                   "-s", book.name, "--task-file", "task.txt")

    def questions(self, result):
        return [q["question"] for q in result.get("all_questions", [])]

    def test_single_condition_is_adopted_and_filled(self):
        result = self.run_case("single", SINGLE)
        self.assertEqual(result["status"], "draft_ready", self.questions(result))
        draft = Path(result["draft"]) if result.get("draft") else next(self.root.glob("single/整合输出/*/草稿/*_v1.docx"))
        with zipfile.ZipFile(draft) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
        for value in ("1.23", "2.56", "3.2", "4.3"):
            self.assertIn(">%s<" % value, xml)

    def test_two_suffix_kinds_still_ask(self):
        result = self.run_case("two", SINGLE + [["VREF_Vmin", "最低电压", "V", 1.1, 2.4]])
        self.assertEqual(result["status"], "needs_answers")
        self.assertTrue(any("多个条件后缀" in q for q in self.questions(result)))

    def test_condition_column_named_gongkuang_is_read(self):
        # The suffix says Vnorm, the 工况 column says the minimum voltage: never adopt it silently.
        rows = [["VREF_Vnorm", "最低电压", "V", 1.23, 2.56], SINGLE[1]]
        result = self.run_case("conflict", rows)
        self.assertEqual(result["status"], "needs_answers")

    def test_summary_names_a_pending_condition_choice(self):
        self.run_case("pending", SINGLE + [["VREF_Vmin", "最低电压", "V", 1.1, 2.4]])
        plan = next(self.root.glob("pending/整合输出/*/plan.json")).read_text("utf-8")
        self.assertNotIn("条件=a/s/k", plan)


@unittest.skipUnless(HAVE_OFFICE_LIBS, "fixture generators")
class ExcludedSourceTests(unittest.TestCase):
    """#2: 'leave the measurements blank' for a source retires that source's follow-up questions."""

    def test_draft_follows_the_exclusion(self):
        with tempfile.TemporaryDirectory() as home:
            rows = SINGLE + [["VREF_Vmin", "最低电压", "V", 1.1, 2.4]]
            book = build_case(Path(home) / "case", rows, sheet="QA7319_B780")
            first = cli(book.parent, "run", "--draft", "--json", "-t", "template.docx", "-s", "spec.docx",
                        "-s", book.name, "--task-file", "task.txt")
            check = next(q["question"].split()[0] for q in first["all_questions"] if "请核对本批原始记录" in q["question"])
            second = cli(book.parent, "answer", first["job"], check + "=1", "--draft", "--json",
                         "--user-quote", "没有本批的原始记录，实测值先留空。")
            self.assertEqual(second["status"], "draft_ready", second.get("all_questions"))


class BomlessTextTests(unittest.TestCase):
    """#1: BOM-less UTF-32 and UTF-16 Chinese text, including text with few ASCII characters."""
    TEXTS = ["# 第三章 电特性\n\n## 3.1 静态参数\n\n基准电压在中间电压条件下测量，结果应在规定范围内。\n",
             "基准电压在中间电压条件下测量结果应在规定范围内输出保持电压同样按此规定" * 3 + "\n",
             "𠀀𠀁扩展汉字 B 区测试\n", "一一一最最最测试一最\n"]

    def test_wide_encodings_without_bom(self):
        for text in self.TEXTS:
            for encoding in ("utf-32-le", "utf-32-be", "utf-16-le", "utf-16-be"):
                with self.subTest(text=text[:8], encoding=encoding):
                    decoded = decode_text(text.encode(encoding))
                    self.assertEqual((decoded.text, decoded.encoding, decoded.warnings), (text, encoding, []))

    def test_utf32_markdown_sections_are_readable(self):
        from dilib.read_other import read_markdown
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / "spec.md"
            path.write_bytes(self.TEXTS[0].encode("utf-32-le"))
            model = read_markdown(str(path))
            self.assertEqual(model["encoding"], "utf-32-le")
            self.assertEqual([s["title"] for s in model["sections"]], ["第三章 电特性", "3.1 静态参数"])


class OfflineInstallAliasTests(unittest.TestCase):
    """#5: the cache reached under another name (8.3 short name on Windows, a symlink elsewhere)."""

    def test_aliased_cache_path_installs(self):
        spec = importlib.util.spec_from_file_location("cmd_install_under_test", REPO / "tools/offline/cmd_install.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as home:
            base = Path(home)
            (base / "LongUserName" / "offline").mkdir(parents=True)
            alias = base / "LONGUS~1"
            try:
                alias.symlink_to(base / "LongUserName", target_is_directory=True)
            except OSError:
                self.skipTest("symbolic links are not available")
            payload = base / "payload.zip"
            with zipfile.ZipFile(payload, "w") as archive:
                archive.writestr("traced-template-fill/SKILL.md", "x")
            digest = hashlib.sha256(payload.read_bytes()).hexdigest()
            with mock.patch.object(module, "install_lock", lambda parent: contextlib.nullcontext()), \
                    mock.patch.object(module.subprocess, "run"):
                module.install(payload, alias / "offline" / digest[:24], digest, ["SKILL.md"])
            self.assertTrue((base / "LongUserName" / "offline" / digest[:24] / "SKILL.md").is_file())


class CachePermissionTests(unittest.TestCase):
    """#4: an unreadable cache is a permission problem, not a damaged kit."""

    def test_permission_error_names_the_location(self):
        from dilib import _bootstrap
        denied = PermissionError(13, "Permission denied", "/cache/pdf-wheels-v2/abc")
        with mock.patch.object(_bootstrap, "_vendor_packages", return_value=(True, [(Path("/kit"), ("a.whl", 1, "0" * 64, None))])), \
                mock.patch.object(_bootstrap, "delivery_mode", return_value="full"), \
                mock.patch.object(_bootstrap, "_unpack", side_effect=denied), \
                mock.patch.dict(_bootstrap._cache, clear=True):
            with self.assertRaises(DIError) as caught:
                _bootstrap.activate_vendor()
        self.assertIn("/cache/pdf-wheels-v2/abc", str(caught.exception))
        self.assertNotIn("请恢复离线套装", str(caught.exception))


class ConversionCleanupTests(unittest.TestCase):
    """#3 guard: a held file in the scratch folder must not turn a written workbook into a failure."""

    def test_locked_scratch_file_keeps_the_result(self):
        def com(progid, kind, pairs, errors):
            for _, dst, _ in pairs:
                Path(dst).write_bytes(b"PK\x03\x04 converted")
            return {os.path.normcase(str(dst)): None for _, dst, _ in pairs}

        def held(path):
            raise PermissionError(32, "being used by another process", str(Path(path) / "diagnostic.log"))
        with tempfile.TemporaryDirectory() as home:
            source, target = Path(home) / "in.xls", Path(home) / "out" / "in.xlsx"
            source.write_bytes(b"\xd0\xcf\x11\xe0 synthetic")
            with mock.patch.dict(os.environ, DI_SHORT_DIR=home), mock.patch.object(office, "_checked_com_batch", com), \
                    mock.patch.object(stage, "_remove_workspace", held), contextlib.redirect_stderr(io.StringIO()):
                result = office._stage_com_batch("Excel.Application", "excel", [(str(source), str(target), "xlsx")])
            self.assertEqual(result, {str(target): None})
            self.assertTrue(target.is_file())


@unittest.skipUnless(os.name == "nt", "Windows ACL inheritance")
class InheritedAclTests(unittest.TestCase):
    """#6: CPython 3.13+ maps mkdir mode 0o700 to a protected DACL that AppContainers cannot open."""

    @staticmethod
    def protected(path):
        import ctypes
        from ctypes import wintypes as wt
        advapi, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
        advapi.GetNamedSecurityInfoW.argtypes = [wt.LPCWSTR, ctypes.c_int, wt.DWORD] + [ctypes.c_void_p] * 4 + [
            ctypes.POINTER(ctypes.c_void_p)]
        advapi.GetNamedSecurityInfoW.restype = wt.DWORD
        advapi.GetSecurityDescriptorControl.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.WORD), ctypes.POINTER(wt.DWORD)]
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        descriptor = ctypes.c_void_p()
        status = advapi.GetNamedSecurityInfoW(str(path), 1, 4, None, None, None, None, ctypes.byref(descriptor))
        if status:
            raise ctypes.WinError(status)
        try:
            control, revision = wt.WORD(), wt.DWORD()
            if not advapi.GetSecurityDescriptorControl(descriptor, ctypes.byref(control), ctypes.byref(revision)):
                raise ctypes.WinError()
            return bool(control.value & 0x1000)  # SE_DACL_PROTECTED
        finally:
            kernel.LocalFree(descriptor)

    def test_created_directories_inherit_their_parent_acl(self):
        base = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / ("ttf-acl-" + os.urandom(4).hex())
        os.mkdir(base)
        try:
            fs.makedirs(base / "models" / "deep")
            fs.mkdir(base / "single")
            self.assertFalse(self.protected(base / "models" / "deep"))
            self.assertFalse(self.protected(base / "single"))
            self.assertFalse(self.protected(fs.mkdtemp(dir=base, prefix="di_stage_")))
            with fs.temporary_directory(dir=base) as folder:
                self.assertFalse(self.protected(folder))
        finally:
            shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
