"""1.4.1: the user's wording can arrive in a file or on stdin instead of the shell command line."""
import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "traced-template-fill" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from dilib.common import DIError
from dilib.textargs import TEXT_ARG_LIMIT, read_text_arg, resolve_text_args
from test_selfcheck import make_docx

QUOTE = '按样品号填写；"未知条件"留空。\n%PATH% & ^ | < > ! 第二行'


class FakeStdin:
    def __init__(self, data, tty=False):
        self.buffer, self.tty = io.BytesIO(data), tty

    def isatty(self):
        return self.tty


class ReadTextArgTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return str(path)

    def test_windows_editor_and_shell_encodings(self):
        crlf = QUOTE.replace("\n", "\r\n") + "\r\n"
        for label, data in (("utf-8", crlf.encode("utf-8")), ("utf-8-bom", b"\xef\xbb\xbf" + crlf.encode("utf-8")),
                            ("Out-File/>", b"\xff\xfe" + crlf.encode("utf-16-le")),
                            ("Set-Content on Chinese Windows", crlf.encode("gbk"))):
            with self.subTest(label=label):
                path = self.write("q.txt", data)
                self.assertEqual(read_text_arg(path, "--task-file"), QUOTE)
                self.assertTrue(os.path.exists(path), "the CLI must not delete the caller's file")

    def test_inline_and_file_forms_record_the_same_text(self):
        args = argparse.Namespace(task="", task_file=self.write("t.txt", "填写电特性记录\n".encode("utf-8")))
        self.assertEqual(resolve_text_args(args).task, "填写电特性记录")

    def test_rejections(self):
        cases = [(b"", "为空"), (b"\n \r\n", "为空"), ("a\x00b".encode("utf-8"), "NUL"),
                 (b"x" * (TEXT_ARG_LIMIT + 1), "1 MiB"), (b"\x81\x30\xff\xfe\x80", "编码须为")]
        for data, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(DIError, message):
                read_text_arg(self.write("bad.txt", data), "--user-quote-file")
        with self.assertRaisesRegex(DIError, "无法读取"):
            read_text_arg(str(self.root / "missing.txt"), "--task-file")

    def test_stdin_rules(self):
        self.assertEqual(read_text_arg("-", "--task-file", FakeStdin("原话\n".encode("utf-16"))), "原话")
        with self.assertRaisesRegex(DIError, "终端"):
            read_text_arg("-", "--task-file", FakeStdin(b"", tty=True))
        both = argparse.Namespace(task=None, task_file="-", user_quote=None, user_quote_file="-")
        with self.assertRaisesRegex(DIError, "只能有一个参数从标准输入"):
            resolve_text_args(both, FakeStdin(b"x"))

    def test_inline_and_file_options_are_exclusive(self):
        args = argparse.Namespace(user_quote="确认", user_quote_file=self.write("q.txt", b"x"))
        with self.assertRaisesRegex(DIError, "只能给一个"):
            resolve_text_args(args)


class CommandLineTests(unittest.TestCase):
    def run_cli(self, *args, stdin=b""):
        env = dict(os.environ, DI_UTF8="1", DI_OCR="off")
        return subprocess.run([sys.executable, "-B", str(SCRIPTS / "di.py"), *map(str, args)], input=stdin,
                              capture_output=True, env=env, timeout=120)

    def test_task_file_creates_the_same_job_text_and_json_errors_stay_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target, source = root / "模板.docx", root / "规范.docx"
            make_docx(str(target))
            make_docx(str(source))
            task = root / ".ttf_task.txt"
            task.write_bytes(b"\xff\xfe" + (QUOTE + "\r\n").encode("utf-16-le"))
            created = self.run_cli("new", "-t", target, "-s", source, "--task-file", task, "--out", root / "out",
                                   "--name", "j1")
            self.assertEqual(created.returncode, 0, created.stdout.decode("utf-8", "replace"))
            job = json.loads((root / "out" / "j1" / "job.json").read_text(encoding="utf-8"))
            self.assertEqual(job["task"], QUOTE)
            self.assertTrue(task.exists())
            clash = self.run_cli("run", "-t", target, "-s", source, "--task", "x", "--task-file", task, "--json",
                                 "--out", root / "out", "--name", "j2")
            self.assertEqual(clash.returncode, 2)
            reply = json.loads(clash.stdout.decode("utf-8"))
            self.assertEqual((reply["status"], reply["next_action"]), ("error", "correct_input"))
            self.assertIn("只能给一个", reply["reason"])
            self.assertNotIn(b"Traceback", clash.stdout + clash.stderr)
            piped = self.run_cli("new", "-t", target, "-s", source, "--task-file", "-", "--out", root / "out",
                                 "--name", "j3", stdin=QUOTE.encode("utf-8"))
            self.assertEqual(piped.returncode, 0, piped.stdout.decode("utf-8", "replace"))
            job = json.loads((root / "out" / "j3" / "job.json").read_text(encoding="utf-8"))
            self.assertEqual(job["task"], QUOTE)

    def test_batch_rejects_two_stdin_arguments(self):
        result = self.run_cli("batch", "answer", "missing.json", "--task-file", "-", "--user-quote-file", "-",
                              "--json", stdin=b"x")
        reply = json.loads(result.stdout.decode("utf-8"))
        self.assertEqual(reply["status"], "error")
        self.assertIn("标准输入", reply["reason"])


if __name__ == "__main__":
    unittest.main()
