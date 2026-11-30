"""Word conversion uses private scratch and preserves user environment and cache permissions."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "traced-template-fill" / "scripts"))
from dilib import fs, office


def _source(folder, name="source.doc"):
    path = Path(folder) / name
    path.write_bytes(b"synthetic Office fixture")
    return str(path)


class WordWorkfileTests(unittest.TestCase):
    @unittest.skipUnless(os.name == 'nt', 'Windows program lookup')
    def test_program_search_uses_only_absolute_configured_installation_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            programs = Path(tmp) / "installed programs"
            programs.mkdir()
            expected = programs / "soffice.exe"
            expected.touch()
            with patch.dict(os.environ, PATH=os.pathsep.join((".", "relative", str(programs)))):
                self.assertEqual(office._program_on_path("soffice"), str(expected))

    def test_published_lo_conversion_survives_a_busy_profile_during_cleanup(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as root:
            src, dst = Path(root) / "note.docx", Path(root) / "out.pdf"
            _source(root, src.name)
            works = []
            def convert(command, **kwargs):
                stage = Path(command[command.index("--outdir") + 1])
                works.append(stage.parent)
                (stage / (Path(command[-1]).stem + ".pdf")).write_bytes(b"fresh")
                return office.subprocess.CompletedProcess(command, 0)
            error = io.StringIO()
            with patch.object(office.subprocess, "run", side_effect=convert), \
                    patch.object(fs, "rmtree", side_effect=OSError("profile busy")), \
                    contextlib.redirect_stderr(error):
                self.assertIsNone(office._lo_convert("soffice", src, "pdf", dst))
            self.assertEqual(dst.read_bytes(), b"fresh")
            self.assertIn("di_stage_", error.getvalue())
            for work in works:
                fs.rmtree(work)

    def test_office_child_keeps_desktop_and_locale_but_omits_unrelated_settings(self):
        from dilib import environment
        with tempfile.TemporaryDirectory() as root:
            registry = Path(root) / "share/registry/main.xcd"
            registry.parent.mkdir(parents=True)
            registry.write_text('<prop oor:name="ooSetupVersionAboutBox"><value>24.8.1.1</value></prop>', encoding="ascii")
            from dilib.child_process import child_environment
            with patch.dict(os.environ, EXAMPLE_API_KEY="test", DI_PRIVATE_NOTE="test", LANG="zh_CN.UTF-8",
                            XDG_RUNTIME_DIR=root), patch.object(office.subprocess, "run") as launch:
                self.assertEqual(environment._lo_version(Path(root) / "program/soffice"), "LibreOffice 24.8.1.1")
                launch.assert_not_called()
                env = child_environment()
                self.assertNotIn("EXAMPLE_API_KEY", env)
                self.assertNotIn("DI_PRIVATE_NOTE", env)
                self.assertEqual((env["LANG"], env["XDG_RUNTIME_DIR"]), ("zh_CN.UTF-8", root))

    def test_child_boundary_rejects_shell_command_text(self):
        from dilib.child_process import run_child
        with patch.object(office.subprocess, "run") as launch:
            with self.assertRaisesRegex(ValueError, "argument vector"):
                run_child("converter document.docx", timeout=1)
            launch.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows dispatches batch files through CMD")
    def test_child_boundary_rejects_implicit_windows_shells(self):
        from dilib.child_process import run_child
        with patch.object(office.subprocess, "run") as launch:
            with self.assertRaisesRegex(ValueError, "native executable"):
                run_child([r"C:\Test\converter.cmd", "document.docx"], timeout=1)
            launch.assert_not_called()

    def test_convert_rejects_format_options_before_launch(self):
        with tempfile.TemporaryDirectory() as root, patch.object(office, "_engines") as engines:
            dst = Path(root) / "result.pdf"
            result = office.convert_many([("sample.docx", dst, "pdf:arbitrary-filter")])
            self.assertIn("格式", result[dst])
            engines.assert_not_called()

    def test_path_search_accepts_only_known_office_programs(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, PATH=tmp):
            other = Path(tmp, "another-tool" + (".exe" if os.name == "nt" else ""))
            other.touch()
            other.chmod(0o755)
            self.assertIsNone(office._program_on_path("another-tool"))

    def test_creates_missing_content_word_under_existing_user_cache(self):
        with tempfile.TemporaryDirectory() as cache:
            with patch.object(office, "_user_internet_cache", return_value=cache):
                self.assertIsNone(office.word_workfile_error())
            self.assertEqual(list((Path(cache) / 'Content.Word').iterdir()), [])

    def test_denied_cache_stops_word_before_com_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = _source(tmp)
            with patch.object(office, "_user_internet_cache", return_value="unused"), \
                 patch.object(office.os, "mkdir", side_effect=PermissionError("denied")), \
                 patch.object(office, "_engines", return_value=[("com", "Word.Application")]), \
                 patch.object(office, "_run_ps", side_effect=AssertionError("must not launch COM")):
                result = office.convert_many([(src, "result.docx", "docx")])
        self.assertIn("Content.Word", result["result.docx"])
        self.assertIn("另存", result["result.docx"])


    def test_missing_registered_cache_tree_is_created_under_existing_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            configured = Path(tmp) / "new user cache" / "Cache"
            with patch.object(office, "_user_internet_cache", return_value=str(configured)):
                self.assertIsNone(office.word_workfile_error())
                self.assertIsNone(office.word_workfile_error())
            self.assertEqual(list((configured / "Content.Word").iterdir()), [])

    def test_bad_host_temp_uses_one_private_scratch_for_the_entire_com_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / "normal user cache"
            invalid = root / "ordinary file"
            invalid.write_bytes(b"not a directory")
            source = _source(root)
            outputs = [root / "output" / (name + ".docx") for name in ("first", "second")]
            work_paths = []

            def run_child(command, **kwargs):
                work = Path(kwargs["cwd"])
                work_paths.append(work)
                self.assertEqual(work.parent, root.resolve())
                self.assertTrue((work / "t").is_dir())
                self.assertEqual(kwargs["env"]["TEMP"], str(work / "t"))
                self.assertEqual(kwargs["env"]["TMP"], kwargs["env"]["TEMP"])
                self.assertEqual(os.environ["TMP"], str(invalid))
                self.assertEqual(Path(command[command.index("-File") + 1]).parent, work)
                self.assertEqual(Path(command[-4]).parent, work)
                jobs = Path(command[-4]).read_text(encoding="utf-8-sig").splitlines()
                self.assertEqual(len(jobs), 2)
                staged = []
                for job in jobs:
                    original, output, _ = job.split("\t")
                    self.assertEqual(Path(original).read_bytes(), Path(source).read_bytes())
                    self.assertEqual(Path(output).parent, work)
                    Path(output).write_bytes(b"example")
                    staged.append(output)
                Path(command[-3]).write_text("".join("OK\t%s\n" % output for output in staged), encoding="utf-8")
                return office.subprocess.CompletedProcess(command, 0)

            with patch.dict(os.environ, TMP=str(invalid), TEMP=str(invalid), DI_SHORT_DIR=tmp, DI_OFFICE_STAGE="always"), \
                    patch.object(office, "_engines", return_value=[("com", "Word.Application")]), \
                    patch.object(office, "_user_internet_cache", return_value=str(cache)), \
                    patch.object(office, "detect", return_value={"powershell":"powershell.exe"}), \
                    patch.object(office.subprocess, "run", side_effect=run_child):
                result = office.convert_many([(source, str(output), "docx") for output in outputs])
                self.assertEqual(result, {str(output): None for output in outputs})
                self.assertEqual(os.environ["TEMP"], str(invalid))
            self.assertEqual(len(work_paths), 1)
            self.assertFalse(work_paths[0].exists())

    def test_nonzero_exit_publishes_only_receipted_nonempty_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = _source(tmp, "input.docx")
            outputs = [Path(tmp, name + ".pdf") for name in ("saved", "missing", "empty", "error", "unreported")]
            for output in outputs:
                output.write_bytes(b"previous")

            def convert(command, **options):
                jobs = Path(command[-4]).read_text(encoding="utf-8-sig").splitlines()
                saved, missing, empty, failed, unreported = [Path(job.split("\t")[1]) for job in jobs]
                saved.write_bytes(b"valid result")
                empty.touch()
                failed.write_bytes(b"incomplete result")
                unreported.write_bytes(b"unacknowledged result")
                Path(command[-3]).write_text(
                    f"OK\t{saved}\nOK\t{missing}\nOK\t{empty}\nERR\t{failed}\tSaveAs refused\n"
                    f"OK\t{failed}\nFATAL\t\tquit failed\n", encoding="utf-8-sig")
                return office.subprocess.CompletedProcess(command, 7)

            with patch.dict(os.environ, DI_SHORT_DIR=tmp), \
                    patch.object(office, "_engines", return_value=[("com", "Word.Application")]), \
                    patch.object(office, "word_workfile_error", return_value=None), \
                    patch.object(office, "detect", return_value={"powershell": "powershell.exe"}), \
                    patch.object(office, "run_child", side_effect=convert):
                statuses = office.convert_many([(source, output, "pdf") for output in outputs])
            self.assertIsNone(statuses[outputs[0]])
            self.assertEqual(outputs[0].read_bytes(), b"valid result")
            for output, reason in zip(outputs[1:], ("未生成有效输出", "未生成有效输出", "SaveAs refused", "quit failed")):
                self.assertIn("退出码 7", statuses[output])
                self.assertIn(reason, statuses[output])
                self.assertEqual(output.read_bytes(), b"previous")

    def test_nonzero_exit_without_result_file_keeps_the_process_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pairs = [(root / "input.docx", root / "output.pdf", 17)]
            with patch.object(office, "_run_ps", return_value=9):
                with self.assertRaisesRegex(office.DIError, "退出码 9.*没有转换回执"):
                    office._com_batch("Word.Application", "word", pairs)

    def test_timeout_after_a_receipt_is_still_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            destination = root / "output.pdf"

            def time_out(command, **options):
                destination.write_bytes(b"in progress")
                Path(command[-3]).write_text(f"OK\t{destination}\n", encoding="utf-8-sig")
                raise office.subprocess.TimeoutExpired(command, options["timeout"])

            with patch.object(office, "detect", return_value={"powershell": "powershell.exe"}), \
                    patch.object(office, "run_child", side_effect=time_out):
                with self.assertRaisesRegex(office.DIError, "转换超时"):
                    office._com_batch("Word.Application", "word", [(root / "input.docx", destination, 17)])

    def test_cache_denial_tries_only_legacy_docx_recovery_once(self):
        from dilib import word_converter
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = _source(root, "local.doc")
            dst, pdf = str(root / "legacy.docx"), str(root / "export.pdf")
            msg = "Content.Word cache unavailable"
            with patch.object(office, "_engines", return_value=[("com", "Word.Application")]), \
                    patch.object(office, "word_workfile_error", return_value=msg) as checked, \
                    patch.object(word_converter, "try_convert_doc", return_value=True) as fallback, \
                    patch.object(office, "_com_batch", side_effect=AssertionError("No COM activation")):
                result = office.convert_many([(source, dst, "docx"), (source, pdf, "pdf")])
            self.assertEqual(result, {dst: None, pdf: msg})
            checked.assert_called_once_with()
            fallback.assert_called_once_with(source, dst)

    def test_word_open_rejection_never_uses_workfile_recovery(self):
        from dilib import word_converter
        with tempfile.TemporaryDirectory() as tmp:
            source = _source(tmp)
            dst = str(Path(tmp) / "out.docx")
            denied = "Word refused to open the document"
            with patch.object(office, "_engines", return_value=[("com", "Word.Application")]), \
                    patch.object(office, "word_workfile_error", return_value=None), \
                    patch.object(office, "_com_batch", return_value={"*": denied}), \
                    patch.object(word_converter, "try_convert_doc") as fallback:
                self.assertEqual(office.convert_many([(source, dst, "docx")]), {dst: denied})
            fallback.assert_not_called()

    def test_concurrent_libreoffice_conversions_have_separate_profiles_and_outputs(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "有空格 #"
            out.mkdir()
            inputs = [root / label / "same.doc" for label in ("one", "two")]
            targets = [out / (p.parent.name + ".pdf") for p in inputs]
            barrier = Barrier(2)
            works = []

            def convert_process(cmd, **kw):
                work = Path(kw["cwd"])
                works.append(work)
                self.assertEqual(work.parent, root.resolve())
                self.assertIn("-env:UserInstallation=" + (work / "p").as_uri(), cmd)
                self.assertEqual({kw["env"][k] for k in ("TMPDIR", "TEMP", "TMP")}, {str(work)})
                stage = Path(cmd[cmd.index("--outdir") + 1])
                self.assertEqual(stage.parent, work)
                barrier.wait(timeout=5)
                (stage / (Path(cmd[-1]).stem + ".pdf")).write_bytes(Path(cmd[-1]).read_bytes())
                return office.subprocess.CompletedProcess(cmd, 0)

            invalid = root / "not-a-temp-dir"
            invalid.write_bytes(b"x")
            for src in inputs:
                src.parent.mkdir()
                src.write_bytes(src.parent.name.encode())
            with patch.dict(os.environ, TEMP=str(invalid), TMP=str(invalid), TMPDIR=str(invalid), DI_SHORT_DIR=tmp), \
                    patch.object(office, "_engines", return_value=[("lo", "test-soffice")]), \
                    patch.object(office.subprocess, "run", side_effect=convert_process), ThreadPoolExecutor(2) as pool:
                jobs = [pool.submit(office.convert_many, [(str(src), str(dst), "pdf")])
                        for src, dst in zip(inputs, targets)]
                self.assertEqual([job.result() for job in jobs], [{str(dst): None} for dst in targets])
            self.assertEqual([dst.read_bytes() for dst in targets], [b"one", b"two"])
            self.assertEqual(len(set(works)), 2)
            self.assertFalse(any(work.exists() for work in works))

    def test_lo_rejects_missing_empty_and_nonzero_results_preserving_existing_dest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "same.pdf"
            source = _source(root, "same.doc")
            target.write_bytes(b"existing")
            for code, write in ((0, None), (0, b""), (7, b"incomplete")):
                def run(cmd, **kw):
                    if write is not None:
                        (Path(cmd[cmd.index("--outdir") + 1]) / (Path(cmd[-1]).stem + ".pdf")).write_bytes(write)
                    return office.subprocess.CompletedProcess(cmd, code)
                with self.subTest(code=code, output=write), patch.object(office.subprocess, "run", side_effect=run):
                    self.assertTrue(office._lo_convert("soffice", source, "pdf", target))
                    self.assertEqual(target.read_bytes(), b"existing")
                    self.assertEqual(set(root.iterdir()), {target, Path(source)})

    def test_com_timeout_advances_to_lo_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "final.pdf"
            source = _source(root)
            calls = []
            def run(cmd, **kw):
                calls.append(cmd[0])
                self.assertGreater(kw["timeout"], 0)
                if cmd[0] == "test-powershell":
                    raise office.subprocess.TimeoutExpired(cmd, kw["timeout"])
                (Path(cmd[cmd.index("--outdir") + 1]) / (Path(cmd[-1]).stem + ".pdf")).write_bytes(b"valid replacement")
                return office.subprocess.CompletedProcess(cmd, 0)
            with patch.object(office, "word_workfile_error", return_value=None), \
                    patch.object(office, "detect", return_value={"powershell": "test-powershell"}), \
                    patch.object(office, "_engines", return_value=[("com", "Word.Application"), ("lo", "soffice")]), \
                    patch.object(office.subprocess, "run", side_effect=run):
                result = office.convert_many([(source, str(target), "pdf")])
            self.assertEqual(calls, ["test-powershell", "soffice"])
            self.assertIsNone(result[str(target)])
            self.assertEqual(target.read_bytes(), b"valid replacement")
            self.assertEqual(set(root.iterdir()), {target, Path(source)})

    def test_metafile_lo_writes_requested_filename_and_lists_only_successes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good, bad = str(root / "renamed.png"), str(root / "old.png")
            source = _source(root, "first.emf")
            Path(bad).write_bytes(b"previous")
            def run(cmd, **kw):
                if Path(cmd[-1]).suffix == ".emf":
                    (Path(cmd[cmd.index("--outdir") + 1]) / (Path(cmd[-1]).stem + ".png")).write_bytes(b"new")
                return office.subprocess.CompletedProcess(cmd, 0)
            with patch.object(office, "detect", return_value={"powershell": None, "soffice": "soffice"}), \
                    patch.object(office.subprocess, "run", side_effect=run):
                result = office.metafile_to_png([(source, good), (root / "missing.wmf", bad)])
            self.assertEqual(result, [good])
            self.assertEqual(Path(good).read_bytes(), b"new")
            self.assertEqual(Path(bad).read_bytes(), b"previous")

    def test_word_2010_uses_verified_converter_before_com(self):
        from dilib import word_converter
        with tempfile.TemporaryDirectory() as tmp:
            source = _source(tmp, "legacy.doc")
            dst = str(Path(tmp) / 'out.docx')
            with patch.object(office, '_engines', return_value=[('com', 'Word.Application')]), \
                    patch.object(office, 'word_workfile_error', return_value=None), \
                    patch.object(word_converter, 'eligible_word_2010_doc', return_value=True), \
                    patch.object(word_converter, 'try_convert_doc', return_value=True) as helper, \
                    patch.object(office, '_com_batch', return_value={}) as com:
                self.assertEqual(office.convert_many([(source, dst, 'docx')]), {dst: None})
                helper.assert_called_once_with(source, dst)
                com.assert_not_called()

    def test_unsuccessful_preferred_converter_defers_to_word(self):
        from dilib import word_converter
        with tempfile.TemporaryDirectory() as tmp:
            source = _source(tmp, "legacy.doc")
            dst = str(Path(tmp) / 'out.docx')
            with patch.object(office, '_engines', return_value=[('com', 'Word.Application')]), \
                    patch.object(office, 'word_workfile_error', return_value=None), \
                    patch.object(word_converter, 'eligible_word_2010_doc', return_value=True), \
                    patch.object(word_converter, 'try_convert_doc', return_value=False) as helper, \
                    patch.object(office, '_com_batch', return_value={'*':'Word refused'}) as com:
                self.assertEqual(office.convert_many([(source, dst, 'docx')]), {dst: 'Word refused'})
                helper.assert_called_once()
                com.assert_called_once()

    def test_previous_backend_denial_prevents_wordconv_recovery(self):
        from dilib import word_converter
        with tempfile.TemporaryDirectory() as tmp:
            source = _source(tmp)
            dst = str(Path(tmp, "out.docx"))
            with patch.object(office, "_engines", return_value=[("com", "KWps.Application"), ("com", "Word.Application")]), \
                    patch.object(office, "_com_batch", return_value={"*":"WPS 拒绝打开"}), \
                    patch.object(office, "word_workfile_error", return_value="Content.Word 不可写"), \
                    patch.object(word_converter, "try_convert_doc") as alternative:
                result = office.convert_many([(source, dst, "docx")])
            self.assertEqual(result[dst], "WPS 拒绝打开")
            alternative.assert_not_called()
