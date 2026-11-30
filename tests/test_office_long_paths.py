"""Exercise Windows paths beyond those accepted by legacy Office."""
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "traced-template-fill" / "scripts"))
from dilib import office, stage
from dilib._bootstrap import _long


@unittest.skipUnless(os.name == "nt", "Windows legacy Office paths")
class OfficeLongPathTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, _long(self.root))
        self.long_dir = self.root
        while len(str(self.long_dir)) < 300:
            self.long_dir /= "长" * 52
        _long(self.long_dir).mkdir(parents=True)

    def backend(self, progid, kind, pairs):
        result = {}
        for src, dst, _ in pairs:
            for path in (src, dst):
                self.assertLess(len(os.fsdecode(path).encode("utf-16-le")) // 2, 255)
                self.assertFalse(os.fsdecode(path).startswith("\\\\?\\"))
            self.assertEqual(Path(src).read_bytes(), b"original")
            Path(dst).write_bytes(b"converted")
            result[os.path.normcase(os.path.abspath(dst))] = None
        return result

    def test_input_output_and_combined_long_paths(self):
        short_src = self.root / "原件.doc"
        long_src = self.long_dir / "原件.doc"
        short_src.write_bytes(b"original")
        _long(long_src).write_bytes(b"original")
        with patch.object(office, "_engines", return_value=[("com", "Word.Application")]), \
                patch.object(office, "word_workfile_error", return_value=None), \
                patch.object(office, "_com_batch", side_effect=self.backend):
            for src, dst in ((long_src, self.root / "结果.docx"),
                             (short_src, self.long_dir / "仅输出.docx"),
                             (long_src, self.long_dir / "两端.docx")):
                with self.subTest(src=src, dst=dst):
                    self.assertEqual(office.convert(src, "docx", dst=dst), dst)
                    self.assertEqual(_long(dst).read_bytes(), b"converted")
                    self.assertEqual(_long(src).read_bytes(), b"original")

    def test_failed_conversion_keeps_existing_long_output(self):
        src, dst = self.long_dir / "原件.doc", self.long_dir / "已有.docx"
        _long(src).write_bytes(b"original")
        _long(dst).write_bytes(b"previous")

        def unsuccessful(_progid, _kind, pairs):
            _, stage, _ = pairs[0]
            self.assertNotEqual(dst, stage)
            Path(stage).write_bytes(b"partial")
            return {"*": "conversion failed"}

        with patch.object(office, "_engines", return_value=[("com", "Word.Application")]), \
                patch.object(office, "word_workfile_error", return_value=None), \
                patch.object(office, "_com_batch", side_effect=unsuccessful):
            self.assertEqual(office.convert_many([(src, dst, "docx")]), {dst: "conversion failed"})
        self.assertEqual(_long(dst).read_bytes(), b"previous")

    def test_output_staging_leaves_room_for_libreoffice_profile(self):
        src = self.root / "原件.doc"
        src.write_bytes(b"original")
        parent = self.root
        while len(str(parent / "结果.docx")) < 214:
            parent /= "长" * min(50, 214 - len(str(parent / "结果.docx")))
        dst = parent / "结果.docx"

        def convert(command, **kw):
            input_path = Path(command[-1])
            output = Path(command[command.index("--outdir") + 1])
            self.assertEqual(input_path, src.resolve())
            self.assertNotEqual(output.parent, parent.resolve())
            self.assertIn("-env:UserInstallation=" + (output.parent / "p").as_uri(), command)
            (output / (input_path.stem + ".docx")).write_bytes(b"converted")
            return office.subprocess.CompletedProcess(command, 0)

        with patch.dict(os.environ, DI_OFFICE_STAGE="auto"), \
                patch.object(office, "_engines", return_value=[("lo", "soffice")]), \
                patch.object(office, "run_child", side_effect=convert):
            self.assertEqual(office.convert_many([(src, dst, "docx")]), {dst: None})
        self.assertEqual(dst.read_bytes(), b"converted")

    def test_staged_windows_copy_preserves_internet_origin(self):
        src = self.long_dir / "标记.doc"
        _long(src).write_bytes(b"original")
        marker = b"[ZoneTransfer]\r\nZoneId=3\r\n"
        Path(str(_long(src)) + ":Zone.Identifier").write_bytes(marker)

        with stage.workspace("word") as work:
            staged_src = work / "in0.doc"
            stage.copy_with_streams(src, staged_src)
            self.assertEqual(Path(str(staged_src) + ":Zone.Identifier").read_bytes(), marker)

        dst = self.root / "输出.docx"
        with patch.object(office, "_engines", return_value=[("com", "Word.Application")]), \
                patch.object(office, "word_workfile_error", return_value=None), \
                patch.object(office, "_com_batch") as backend:
            self.assertIn("受保护", office.convert_many([(src, dst, "docx")])[dst])
            backend.assert_not_called()
        self.assertEqual(Path(str(_long(src)) + ":Zone.Identifier").read_bytes(), marker)
