"""Run a native child against the same short paths an Office converter would see."""
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "traced-template-fill" / "scripts"))
from dilib import fs, office, stage


class OfficeStagingTests(unittest.TestCase):
    def test_libreoffice_same_native_paths_for_short_and_long_unicode_inputs(self):
        child = (
            "import os, pathlib, sys\n"
            "src, target = map(pathlib.Path, sys.argv[1:3])\n"
            "for p in (src, target, pathlib.Path.cwd(), pathlib.Path(os.environ['TEMP'])):\n"
            "    assert len(str(p).encode('utf-16-le')) // 2 <= 259\n"
            "    assert not str(p).startswith('\\\\\\\\?\\\\')\n"
            "assert src.name == 'in0.docx', src\n"
            "assert src.parent == pathlib.Path.cwd(), src\n"
            "assert target.parent.parent == pathlib.Path.cwd(), target\n"
            "target.write_bytes(src.read_bytes())\n"
        )
        native = office.run_child
        with fs.temporary_directory(dir=tempfile.gettempdir()) as home:
            root = Path(home)
            long_dir = root
            while len(str(long_dir)) < 320:
                long_dir /= "空 格𠀀%#" * 10
            fs.makedirs(long_dir)
            workspaces = []

            def launch(command, **options):
                work = Path(options["cwd"])
                workspaces.append(work)
                self.assertEqual(work.parent, root.resolve())
                self.assertIn("-env:UserInstallation=" + (work / "p").as_uri(), command)
                self.assertIn("DisableMacrosExecution", fs.read_text(work / "p/user/registrymodifications.xcu"))
                output = Path(command[command.index("--outdir") + 1]) / (Path(command[-1]).stem + ".pdf")
                return native([sys.executable, "-I", "-c", child, command[-1], str(output)], **options)

            with patch.dict(os.environ, DI_SHORT_DIR=home, DI_OFFICE_STAGE="always", LANG="C"), \
                    patch.object(office, "_engines", return_value=[("lo", "stand-in")]), \
                    patch.object(office, "run_child", side_effect=launch):
                for folder in (root, long_dir):
                    source, output = folder / "中文𠀀.docx", folder / "最终.pdf"
                    fs.write_bytes(source, b"portable contents")
                    self.assertEqual(office.convert_many([(source, output, "pdf")]), {output: None})
                    self.assertEqual(fs.read_bytes(output), fs.read_bytes(source))
            self.assertEqual(len(set(workspaces)), 2)
            self.assertFalse(any(fs.exists(work) for work in workspaces))

    def test_auto_still_stages_when_excel_input_exceeds_218_units(self):
        root = Path.cwd().anchor
        at_limit = root + "a" * (218 - len(root) - 5) + ".xlsx"
        over_limit = root + "a" + at_limit[len(root):]
        with patch.dict(os.environ, DI_OFFICE_STAGE="auto"):
            self.assertFalse(stage.needs_input_copy(at_limit, "excel"))
            self.assertTrue(stage.needs_input_copy(over_limit, "excel"))
            self.assertFalse(stage.needs_input_copy(over_limit, "word"))

    def test_html_keeps_converter_generated_resources_after_staging_cleanup(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home)
            src, dst = root / "source.docx", root / "export.html"
            src.write_bytes(b"synthetic document")

            def launch(command, **options):
                source = Path(command[-1])
                out = Path(command[command.index("--outdir") + 1])
                image = out / (source.stem + "_html_0.png")
                image.write_bytes(b"illustration")
                (out / (source.stem + ".html")).write_text(f'<img src="{image.name}">', encoding="ascii")
                return office.subprocess.CompletedProcess(command, 0)

            with patch.dict(os.environ, DI_OFFICE_STAGE="always"), \
                    patch.object(office, "run_child", side_effect=launch):
                self.assertIsNone(office._lo_convert("stand-in", src, "html", dst))
            asset = dst.read_text(encoding="ascii").split('"')[1]
            self.assertEqual((root / asset).read_bytes(), b"illustration")

    def test_cleanup_is_limited_to_generated_stale_directories(self):
        with tempfile.TemporaryDirectory() as home:
            base = Path(home)
            stale = base / "di_stage_old_1234"
            recent = base / "di_stage_new_1234"
            unrelated = base / "di_stage_my files"
            stamp = time.time() - 90000
            for entry in (stale, recent, unrelated):
                entry.mkdir()
                if entry != recent:
                    os.utime(entry, (stamp, stamp))
            with patch.dict(os.environ, DI_SHORT_DIR=home), stage.workspace("word") as work:
                self.assertFalse(stale.exists())
                self.assertTrue(recent.exists())
                self.assertTrue(unrelated.exists())
                self.assertEqual(work.parent, base.resolve())
            self.assertFalse(work.exists())

    @unittest.skipUnless(os.name == "nt", "CopyFileW preserves the Windows read-only attribute")
    def test_read_only_input_does_not_keep_its_staged_copy(self):
        with tempfile.TemporaryDirectory() as home:
            original = Path(home) / "read-only.doc"
            original.write_bytes(b"synthetic")
            original.chmod(stat.S_IREAD)
            try:
                with patch.dict(os.environ, DI_SHORT_DIR=home), stage.workspace("word") as work:
                    staged = stage.prepare_input(original, work, "word", force=True)
                    self.assertEqual(staged.read_bytes(), original.read_bytes())
                self.assertFalse(work.exists())
                self.assertTrue(original.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
            finally:
                original.chmod(stat.S_IWRITE)

    @unittest.skipUnless(os.name == "nt", "Windows network and removable drive policies")
    def test_network_classification_and_removable_disk_apply_independent_of_length(self):
        with fs.temporary_directory(dir=tempfile.gettempdir()) as home:
            root = Path(home)
            for label in ("short.doc", "长" * 228 + ".doc"):
                source = root / label
                fs.write_bytes(source, b"synthetic")
                with self.subTest(length=len(str(source))), patch.dict(os.environ, DI_OFFICE_STAGE="auto"):
                    with patch.object(stage, "drive_type", return_value=4), patch.object(stage, "_network_zone", return_value=1):
                        output = stage.prepare_input(source, root, "word")
                        self.assertNotEqual(output, source)
                        self.assertEqual(fs.read_bytes(str(output) + ":Zone.Identifier"), b"[ZoneTransfer]\r\nZoneId=1\r\n")
                        fs.unlink(output)
                    with patch.object(stage, "drive_type", return_value=4), patch.object(stage, "_network_zone", return_value=None):
                        with self.assertRaisesRegex(OSError, "受保护"):
                            stage.prepare_input(source, root, "word")
                    with patch.object(stage, "drive_type", return_value=2):
                        self.assertEqual(fs.read_bytes(stage.prepare_input(source, root, "word", force=True)), b"synthetic")
                        fs.unlink(root / "in0.doc")

    @unittest.skipUnless(os.name == "nt", "GDI+ uses the Windows PowerShell job-file protocol")
    def test_metafile_uses_short_input_output_control_and_cleanup(self):
        with fs.temporary_directory(dir=tempfile.gettempdir()) as home:
            root = Path(home)
            folder = root / ("长" * 215)
            fs.mkdir(folder)
            source, output = folder / "图.emf", folder / "图.png"
            fs.write_bytes(source, b"fake emf")
            workspaces = []

            def launch(command, **options):
                work = Path(options["cwd"])
                workspaces.append(work)
                self.assertEqual(Path(options["scratch"]), work / "t")
                self.assertTrue((work / "t").is_dir())
                self.assertEqual(Path(command[-2]), work / "jobs.txt")
                self.assertEqual(Path(command[-1]), work / "result.txt")
                src, dst, scale = fs.read_text(command[-2], encoding="utf-8-sig").strip().split("\t")
                self.assertEqual(Path(src), work / "in0.emf")
                self.assertEqual(Path(dst), work / "out0.png")
                self.assertEqual(scale, "2.0")
                self.assertEqual(fs.read_bytes(src), b"fake emf")
                fs.write_bytes(dst, b"fake png")
                fs.write_text(command[-1], "OK\t" + dst + "\n", encoding="utf-8-sig")
                return office.subprocess.CompletedProcess(command, 0)

            with patch.dict(os.environ, DI_SHORT_DIR=home, DI_OFFICE_STAGE="always"), \
                    patch.object(office, "detect", return_value={"powershell": "not launched"}), \
                    patch.object(office, "run_child", side_effect=launch):
                self.assertEqual(office.metafile_to_png([(source, output)]), [output])
                self.assertEqual(fs.read_bytes(output), b"fake png")
            self.assertEqual(len(workspaces), 1)
            self.assertFalse(fs.exists(workspaces[0]))

    @unittest.skipUnless(os.name == "nt", "Windows Office File Block policy")
    def test_administrative_file_block_disables_alternate_engines(self):
        from dilib import word_converter
        with tempfile.TemporaryDirectory() as home:
            source, output = Path(home) / "input.doc", Path(home) / "output.pdf"
            source.write_bytes(b"no native document contents")
            with patch("dilib.environment._progid_ver", return_value=14), \
                    patch.object(word_converter, "_file_block_configured", return_value=True), \
                    patch.object(office, "_engines", return_value=[("lo", "libreoffice"), ("com", "Word.Application")]), \
                    patch.object(office, "word_workfile_error", return_value=None), \
                    patch.object(office, "_com_batch", return_value={"*": "File Block"}) as com, \
                    patch.object(office, "_lo_convert") as lo:
                self.assertEqual(office.convert_many([(source, output, "pdf")]), {output: "File Block"})
                com.assert_called_once()
                lo.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "NTFS attachment metadata")
    def test_protected_source_cannot_fall_back_or_reuse_cached_conversion(self):
        from dilib.common import DIError
        with tempfile.TemporaryDirectory() as home:
            root = Path(home)
            src, dst = root / "unsafe.doc", root / "final.docx"
            src.write_bytes(b"original")
            dst.write_bytes(b"old result")
            with patch.object(office, "_engines", return_value=[("lo", "not launched")]), \
                    patch.object(office, "run_child") as launch, \
                    patch.object(office, "file_sha1", return_value="unchanged"):
                (root / "unsafe_unchanged.docx").write_bytes(b"cached")
                Path(str(src) + ":Zone.Identifier").write_bytes(b"[ZoneTransfer]\r\nZoneId=3\r\n")
                self.assertIn("受保护", office.convert_many([(src, dst, "docx")])[dst])
                with self.assertRaisesRegex(DIError, "受保护"):
                    office.convert(src, "docx", cache_dir=root)
                launch.assert_not_called()
            self.assertEqual(dst.read_bytes(), b"old result")

    def test_unblock_clears_only_an_untrusted_local_mark(self):
        windows_os = SimpleNamespace(name="nt", path=os.path)
        with tempfile.TemporaryDirectory() as folder, patch.object(stage, "os", windows_os):
            source = Path(folder) / "downloaded.doc"
            fs.write_bytes(source, b"content")
            with patch.object(stage, "_zone_data", return_value=b"[ZoneTransfer]\r\nZoneId=3\r\n"), \
                    patch.object(stage, "drive_type", return_value=3), \
                    patch.object(stage.fs, "unlink") as removed:
                self.assertIn("已解除", stage.unblock(source))
                removed.assert_called_once()
            with patch.object(stage, "_zone_data", return_value=b"[ZoneTransfer]\r\nZoneId=3\r\n"), \
                    patch.object(stage, "drive_type", return_value=4):
                with self.assertRaises(OSError):
                    stage.unblock(source)

    def test_unblock_on_posix_leaves_the_file_alone(self):
        posix_os = SimpleNamespace(name="posix", path=os.path)
        with tempfile.TemporaryDirectory() as folder, patch.object(stage, "os", posix_os):
            source = Path(folder) / "downloaded.doc"
            fs.write_bytes(source, b"content")
            with patch.object(stage, "_zone_data") as zone_data, patch.object(stage.fs, "unlink") as removed:
                self.assertIn("不需要解除下载标记", stage.unblock(source))
                zone_data.assert_not_called()
                removed.assert_not_called()
            self.assertEqual(fs.read_bytes(source), b"content")
