"""1.4.1: one decoder for text sources, evidence CSV and batch manifests."""
import csv
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "traced-template-fill" / "scripts"))
from dilib import content, evidence, read_other
from dilib.batch_workflow import read_rows
from dilib.common import TEXT_DECODER_VERSION, DIError, decode_text, normalize_quote

SAMPLE = "名称\t数值\n参考电压\t0.50\n"


class DecodeTextTests(unittest.TestCase):
    def test_marked_encodings_including_utf32_before_utf16(self):
        cases = [(b"\xef\xbb\xbf" + SAMPLE.encode("utf-8"), "utf-8-sig"),
                 (b"\xff\xfe" + SAMPLE.encode("utf-16-le"), "utf-16-le"),
                 (b"\xfe\xff" + SAMPLE.encode("utf-16-be"), "utf-16-be"),
                 (b"\xff\xfe\x00\x00" + SAMPLE.encode("utf-32-le"), "utf-32-le"),
                 (b"\x00\x00\xfe\xff" + SAMPLE.encode("utf-32-be"), "utf-32-be")]
        for raw, encoding in cases:
            with self.subTest(encoding=encoding):
                decoded = decode_text(raw)
                self.assertEqual((decoded.text, decoded.encoding, decoded.bom, decoded.warnings),
                                 (SAMPLE, encoding, True, []))
                self.assertIn("带 BOM", decoded.label)

    def test_utf16_bom_followed_by_nul_is_not_taken_for_utf32(self):
        raw = b"\xff\xfe" + "\x00名称,1\n".encode("utf-16-le")
        self.assertEqual(decode_text(raw).encoding, "utf-16-le")

    def test_unmarked_wide_text_is_recognized_by_its_zero_bytes(self):
        for encoding in ("utf-16-le", "utf-16-be", "utf-32-le"):
            with self.subTest(encoding=encoding):
                decoded = decode_text(SAMPLE.encode(encoding))
                self.assertEqual((decoded.text, decoded.encoding, decoded.bom), (SAMPLE, encoding, False))

    def test_utf8_with_an_embedded_nul_stays_utf8(self):
        from dilib.textargs import read_text_arg
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "task.txt"
            for text in ("abc\x00de", "a\x00bc", "参数 A\x00B"):
                with self.subTest(text=text):
                    raw = text.encode("utf-8")
                    self.assertEqual(decode_text(raw).text, text)
                    path.write_bytes(raw)
                    with self.assertRaisesRegex(DIError, "NUL"):
                        read_text_arg(str(path), "--task-file")

    def test_surrogate_pair_straddles_sample_boundary(self):
        text = "# 说明\n" + "规" * (32767 - len("# 说明\n")) + "𠀀结束"
        for encoding in ("utf-16-le", "utf-16-be"):
            with self.subTest(encoding=encoding):
                decoded = decode_text(text.encode(encoding))
                self.assertEqual((decoded.text, decoded.encoding), (text, encoding))

    def test_utf8_then_gb18030(self):
        self.assertEqual(decode_text(SAMPLE.encode("utf-8")).encoding, "utf-8")
        decoded = decode_text(SAMPLE.encode("gbk"))
        self.assertEqual((decoded.text, decoded.encoding), (SAMPLE, "gb18030"))

    def test_truncated_final_utf8_character_stays_utf8(self):
        raw = "参考电压 0.50 μ".encode("utf-8")[:-1]
        decoded = decode_text(raw)
        self.assertEqual(decoded.encoding, "utf-8")
        self.assertTrue(decoded.text.startswith("参考电压 0.50 "))
        self.assertEqual(len(decoded.warnings), 1)
        with self.assertRaisesRegex(DIError, "不完整"):
            decode_text(raw, strict=True)

    def test_unknown_bytes_warn_or_stop(self):
        raw = b"\x81\x30\xff\xfe\x80"           # neither UTF-8 nor GB18030
        decoded = decode_text(raw, what="样本")
        self.assertEqual(decoded.encoding, "latin-1")
        self.assertIn("Latin-1", decoded.warnings[0])
        with self.assertRaisesRegex(DIError, "编码须为"):
            decode_text(raw, strict=True)

    def test_normalize_quote_keeps_every_other_character(self):
        self.assertEqual(normalize_quote("a\r\nb\rc  \n\n"), "a\nb\nc  ")
        self.assertEqual(normalize_quote('"%PATH%" ^&|<>'), '"%PATH%" ^&|<>')


class TextSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_excel_unicode_text_is_split_into_columns(self):
        path = self.root / "unicode.csv"
        path.write_bytes(b"\xff\xfe" + "样品\t参考电压\r\n1\t0.50\r\n2\t2.41\r\n".encode("utf-16-le"))
        model = read_other.read_csv(path)
        rows = model["sheets"][0]["rows"]
        self.assertEqual(rows[0], ["样品", "参考电压"])
        self.assertEqual(model["sheets"][0]["numeric_text"]["B2"], "0.50")
        self.assertEqual(model["encoding_label"], "UTF-16 LE（带 BOM）")
        self.assertNotIn("read_warnings", model)

    def test_quoted_line_breaks_stay_in_one_cell(self):
        path = self.root / "quoted.csv"
        path.write_bytes('名称,备注\r\nA,"第一行\r\n第二行"\r\n'.encode("gbk"))
        rows = read_other.read_csv(path)["sheets"][0]["rows"]
        self.assertEqual(rows[1], ["A", "第一行\r\n第二行"])

    def test_gbk_markdown_has_no_replacement_characters(self):
        path = self.root / "规范.md"
        path.write_bytes("# 电特性\n\n参考电压 2 V 至 5 V。\n".encode("gbk"))
        model = read_other.read_markdown(path)
        self.assertEqual(model["encoding"], "gb18030")
        self.assertNotIn("\ufffd", json.dumps(model, ensure_ascii=False))
        self.assertTrue(any("参考电压" in b.get("text", "") for b in model["blocks"]))

    def test_fallback_is_reported_as_read_warning(self):
        path = self.root / "odd.txt"
        path.write_bytes(b"\x81\x30\xff\xfe\x80 text")
        model = read_other.read_txt(path)
        self.assertEqual(model["encoding"], "latin-1")
        self.assertTrue(model["read_warnings"])

    def test_text_models_rebuild_once_for_a_new_decoder(self):
        path = self.root / "data.csv"
        path.write_bytes(b"\xff\xfe" + "a\tb\r\n1\t2\r\n".encode("utf-16-le"))
        cache = self.root / "cache"
        first = content.load_model(str(path), str(cache))
        self.assertEqual(first["_text_decoder"], TEXT_DECODER_VERSION)
        stored = next((cache / "models").glob("*.json"))
        old = json.loads(stored.read_text(encoding="utf-8"))
        old.pop("_text_decoder")
        old["sheets"][0]["rows"] = [["garbled"]]
        stored.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
        again = content.load_model(str(path), str(cache))
        self.assertEqual(again["sheets"][0]["rows"][0], ["a", "b"])

    def test_office_models_ignore_the_text_decoder_version(self):
        from test_selfcheck import make_docx
        path = self.root / "规范.docx"
        make_docx(str(path))
        cache = self.root / "cache"
        content.load_model(str(path), str(cache))
        stored = next((cache / "models").glob("*.json"))
        marked = json.loads(stored.read_text(encoding="utf-8"))
        marked["_cache_probe"] = True
        stored.write_text(json.dumps(marked, ensure_ascii=False), encoding="utf-8")
        with patch.object(content, "TEXT_DECODER_VERSION", TEXT_DECODER_VERSION + 1):
            self.assertTrue(content.load_model(str(path), str(cache)).get("_cache_probe"))

    def test_evidence_csv_reads_utf16_and_refuses_guessing(self):
        good = self.root / "清单.csv"
        good.write_bytes(b"\xff\xfe" + "标签,测试号\r\nVREF,1\r\n".encode("utf-16-le"))
        rows, digest = evidence.read_csv_evidence(good)
        self.assertEqual(rows, [{"标签": "VREF", "测试号": "1"}])
        self.assertEqual(len(digest), 64)
        bad = self.root / "bad.csv"
        bad.write_bytes(b"\x81\x30\xff,\x80\r\n")
        with self.assertRaisesRegex(DIError, "证据 CSV 编码须为"):
            evidence.read_csv_evidence(bad)

    def test_batch_manifest_saved_by_chinese_excel(self):
        path = self.root / "批量清单.csv"
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerows([["目标", "源文件"], ["甲/模板.docx", "甲/规范.docx;甲/测试.xlsx"]])
        path.write_bytes(stream.getvalue().encode("gbk"))
        self.assertEqual(read_rows(path), [{"目标": "甲/模板.docx", "源文件": "甲/规范.docx;甲/测试.xlsx"}])


if __name__ == "__main__":
    unittest.main()
