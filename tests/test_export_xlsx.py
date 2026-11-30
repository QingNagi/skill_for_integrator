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


@unittest.skipUnless(HAVE_OFFICE_LIBS, "fixture generators")
class DeliveredFormatTests(unittest.TestCase):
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
