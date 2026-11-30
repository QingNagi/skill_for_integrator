"""Excel export of a filled record, and delivery of exactly the requested formats."""
import tempfile
import unittest
from pathlib import Path

from test_open_issues import HAVE_OFFICE_LIBS


@unittest.skipUnless(HAVE_OFFICE_LIBS, "fixture generators")
class XlsxExportTests(unittest.TestCase):
    def test_tables_become_sheets_with_merges_and_text(self):
        from docx import Document
        from openpyxl import load_workbook
        from dilib.export_xlsx import docx_to_xlsx

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            doc = Document()
            doc.add_heading("验证记录", 0)
            doc.add_paragraph("说明文字")
            table = doc.add_table(rows=2, cols=3)
            table.cell(0, 0).merge(table.cell(0, 2)).text = "电特性"
            for cell, text in zip(table.rows[1].cells, ["参数", "极值", "实测"]):
                cell.text = text
            table.add_row().cells[0].text = "VIH"
            table.rows[2].cells[1].text = "2"
            table.rows[2].cells[2].text = "合格"
            source, target = root / "final.docx", root / "final.xlsx"
            doc.save(source)
            docx_to_xlsx(source, target)
            book = load_workbook(target)
            self.assertIn("正文", book.sheetnames)
            self.assertTrue(any(name.startswith("表") for name in book.sheetnames))
            table_sheet = book[[name for name in book.sheetnames if name.startswith("表")][0]]
            self.assertEqual(table_sheet["A1"].value, "电特性")
            self.assertIn("A1:C1", {str(rng) for rng in table_sheet.merged_cells.ranges})
            self.assertEqual(table_sheet["A2"].value, "参数")
            self.assertEqual(table_sheet["A3"].value, "VIH")
            self.assertEqual(table_sheet["C3"].value, "合格")


class FormatRequestTests(unittest.TestCase):
    def test_output_verb_selects_formats_and_source_files_do_not(self):
        from dilib.filetypes import original_final, requested_final_formats
        self.assertEqual(requested_final_formats("把规范填入记录，输出 PDF 和 Excel。"), ["pdf", "xlsx"])
        self.assertEqual(requested_final_formats("生成 markdown 记录，保持原模板格式。"), ["md", "original"])
        self.assertEqual(requested_final_formats("源文件是 PDF，数据表是 Excel，填进 Word。"), [])
        self.assertEqual(original_final("a.doc"), "doc")
        self.assertEqual(original_final("a.docx"), "docx")
        self.assertEqual(original_final("a.rtf"), "rtf")

    def test_format_inference_preserves_positive_requests_and_source_only_phrases(self):
        from dilib.filetypes import requested_final_formats
        self.assertEqual(requested_final_formats("请交付 RTF 和 DOCX，无需导出 PDF。"), ["rtf", "docx"])
        self.assertEqual(requested_final_formats("生成验证记录，Excel 作为来源。"), [])
        self.assertEqual(requested_final_formats("只给我旧版 Word（.doc）。"), ["doc"])
        self.assertEqual(requested_final_formats("给我 Word 终稿。不要保持原模板格式。"), ["docx"])

    def test_excel_sheet_names_and_precision_are_portable(self):
        from dilib.export_xlsx import _cell, _sheet_name
        used = {"正文".casefold(), "History".casefold()}
        self.assertEqual(_sheet_name("正文", used), "正文~2")
        self.assertEqual(_sheet_name("Signal", used), "Signal")
        self.assertEqual(_sheet_name("signal", used), "signal~2")
        self.assertEqual(_sheet_name("History", used), "History~2")
        self.assertIn('t="inlineStr"', _cell("A1", "123456789012345.678"))
        self.assertIn('t="inlineStr"', _cell("A1", "0000123"))
        self.assertEqual(_cell("A1", "12.3456789012345"), '<c r="A1"><v>12.3456789012345</v></c>')

    def test_excel_column_width_uses_the_longest_display_line(self):
        from xml.etree import ElementTree
        from dilib.export_xlsx import NS, _sheet_xml
        root = ElementTree.fromstring(_sheet_xml([["参考电压VREF", "一二三四五六七八\nABCDEFGHIJ"]], []))
        self.assertEqual([col.get("width") for col in root.findall(".//{%s}col" % NS)], ["14", "18"])


@unittest.skipUnless(HAVE_OFFICE_LIBS, "fixture generators")
class DeliveredFormatTests(unittest.TestCase):
    def test_sibling_drafts_do_not_replace_existing_provenance(self):
        from docx import Document
        from dilib.delivery import deliver_draft
        from dilib.job import Job

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            jobs = []
            for name, content in (("alpha", b"alpha data"), ("beta", b"beta data")):
                target = root / (name + ".docx")
                Document().save(target)
                incoming = root / name
                incoming.mkdir()
                source = incoming / "同名数据.csv"
                source.write_bytes(content)
                job = Job.create(str(target), [str(source)], out_root=str(root / "整合输出"), name=name)
                draft = Path(job.p("草稿", name + "_草稿_v1.docx"))
                snapshot = draft.parent / "源文件快照" / source.name
                snapshot.parent.mkdir(parents=True)
                snapshot.write_bytes(content)
                Document().save(draft)
                jobs.append((job, draft, snapshot))
            (first, first_draft, first_source), (second, second_draft, second_source) = jobs
            before = deliver_draft(first, str(first_draft))
            self.assertTrue(before["delivered"])
            self.assertTrue(deliver_draft(first, str(first_draft))["delivered"])
            self.assertEqual(len(first.data["delivered"]), 1)
            public_snapshot = Path(before["snapshots"]) / first_source.name
            public_draft = Path(before["draft"])
            self.assertEqual(public_snapshot.read_bytes(), b"alpha data")

            conflict = deliver_draft(second, str(second_draft))
            self.assertFalse(conflict["delivered"])
            self.assertEqual(Path(conflict["draft"]), second_draft)
            self.assertEqual(Path(conflict["snapshots"]), second_source.parent)
            self.assertTrue(any("同名数据.csv" in warning for warning in conflict["warnings"]))
            self.assertFalse((root / "beta_草稿.docx").exists())
            self.assertTrue(public_draft.is_file())
            self.assertEqual(public_snapshot.read_bytes(), b"alpha data")
            self.assertEqual(second_source.read_bytes(), b"beta data")

    def test_markdown_delivery_resolves_paragraph_and_table_images(self):
        import base64
        import re
        from urllib.parse import unquote
        from docx import Document
        from dilib.delivery import deliver_final
        from dilib.export_md import docx_to_md
        from dilib.job import Job

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image_data = base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/lV8AAAAASUVORK5CYII=")
            image = root / "sample.png"
            image.write_bytes(image_data)
            template = root / "信号 (1).docx"
            source = root / "来源.txt"
            source.write_text("测试", encoding="utf-8")
            document = Document()
            document.add_picture(str(image))
            table = document.add_table(rows=1, cols=1)
            table.cell(0, 0).paragraphs[0].add_run().add_picture(str(image))
            document.save(template)
            job = Job.create(str(template), [str(source)], out_root=str(root / "整合输出"), name="job")
            markdown = Path(job.dir) / "信号 (1)_终稿.md"
            assets = []
            docx_to_md(str(template), str(markdown), assets=assets)
            delivery = deliver_final(job, [str(markdown)], formats=["md"], assets={str(markdown): assets})
            delivered, = map(Path, delivery["delivered"])
            urls = re.findall(r"!\[[^\]]+\]\(([^ )]+)\)", delivered.read_text(encoding="utf-8"))
            self.assertEqual(len(urls), 2)
            self.assertEqual(urls[0], urls[1])
            asset = delivered.parent / unquote(urls[0])
            self.assertEqual(asset.read_bytes(), image_data)
            self.assertEqual(delivery["assets"], [str(asset)])

    def test_delivery_copies_only_the_requested_formats(self):
        from docx import Document
        from dilib.delivery import deliver_final
        from dilib.job import Job

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            Document().save(root / "template.docx")
            (root / "source.txt").write_text("来源", encoding="utf-8")
            job = Job.create(str(root / "template.docx"), [str(root / "source.txt")],
                             out_root=str(root / "整合输出"), name="job")
            docx, xlsx = Path(job.dir) / "job.docx", Path(job.dir) / "job.xlsx"
            docx.write_bytes(b"docx")
            xlsx.write_bytes(b"xlsx")
            delivered = deliver_final(job, [str(docx), str(xlsx)], formats=["xlsx"])
            self.assertEqual([Path(path).name for path in delivered["delivered"]], ["job.xlsx"])
            self.assertFalse((root / "job.docx").exists())


if __name__ == "__main__":
    unittest.main()
