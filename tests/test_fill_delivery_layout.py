"""Reported workflow: xlsx spec table, PASSED verdicts, table layout and delivery beside the template."""
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_open_issues import HAVE_OFFICE_LIBS, cli


def _question_args(questions):
    args = []
    for q in questions:
        qid = q["question"].split(" ", 1)[0]
        choice = 1
        if "无来源字段" not in q["question"]:
            choice = min(2, len(q["options"]))
        args.append("%s=%d" % (qid, choice))
    return args


@unittest.skipUnless(HAVE_OFFICE_LIBS, "fixture generators")
class XlsxSpecAndDelivery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        from docx import Document
        from openpyxl import Workbook

        target = Document()
        target.add_heading("验证记录", 0)
        table = target.add_table(rows=1, cols=8)
        for cell, text in zip(table.rows[0].cells,
                              ["参数名称", "测试条件", "极值最小", "极值最大", "单位", "1#", "2#", "3#"]):
            cell.text = text
        for _ in range(3):
            table.add_row()
        target.save(self.root / "template.docx")

        spec = Workbook()
        sheet = spec.active
        sheet.title = "实测数据"
        sheet.append(["验证记录实测数据填写表"])
        sheet.append(["只填写浅色单元格"])
        sheet.append(["产品名称规格型号", None, "批号", None, "验证项目"])
        sheet.append([])
        sheet.append([])
        sheet.append(["序号", "测试参数", "测试条件", "极值最小", "极值最大", "单位", "实测值 1#", "实测值 2#", "实测值 3#"])
        rows = [("参考电压VREF", "VDD=3.3V", "1", "5", "V"),
                ("TTL输入高电平电压VIH", "VDD=3.15V", "2", "VDD", "V"),
                ("TTL输入低电平电压VIL", "VDD=3.45V", "GND", "0.8", "V")]
        for index, row in enumerate(rows, 1):
            sheet.append([index, *row, None, None, None])
        spec.create_sheet("填写说明").append(["原始记录为 PASSED 的判定类项目，填写“合格”。"])
        spec.save(self.root / "spec.xlsx")

        data = Workbook()
        data_sheet = data.active
        data_sheet.title = "Sheet1"
        data_sheet.append(["测试项", "1", "2", "3"])
        data_sheet.append(["VREF_Vnorm", 1.234567, 1.23, 1.2])
        for label in ("VIH_1", "VIH_2", "VIL_1", "VIL_2"):
            data_sheet.append([label, "PASSED", "PASSED", "PASSED"])
        data.save(self.root / "data.xlsx")

        (self.root / "task.txt").write_text(
            "把 spec.xlsx 的规范填入记录，实测值用 data.xlsx。已核对本批原始记录，data.xlsx 属于本批；"
            "仅取 Vnorm；未注明条件的项目均适用，纳入填写。VREF、VIH、VIL 的单位和工况已核对，与本批一致。"
            "VIH_1、VIH_2、VIL_1、VIL_2 均属于本记录行，按选定方式汇总。"
            "同一参数同一样品多次测量填范围；原始记录为 PASSED 的判定类项目，填写“合格”。",
            encoding="utf-8")

    def test_spec_xlsx_judgment_layout_and_docx_delivery(self):
        result = cli(self.root, "run", "--json", "-t", "template.docx", "-s", "spec.xlsx",
                    "-s", "data.xlsx", "--task-file", "task.txt")
        self.assertEqual(result["status"], "needs_answers", result)
        self.assertFalse(any("多个表格文件" in q["question"] for q in result.get("all_questions", [])),
                         "the empty fill form must not be offered as measurement data")
        job = result["job"]
        quote = ("已核对本批原始记录，data.xlsx 属于本批；仅取 Vnorm；未注明条件的项目均适用，纳入填写；"
                 "VREF、VIH、VIL 的单位和工况与本批一致；VIH_1、VIH_2、VIL_1、VIL_2 均属于本记录行，按选定方式汇总。")
        for _ in range(4):
            if result["status"] != "needs_answers":
                break
            args = _question_args(result.get("all_questions", []))
            result = cli(self.root, "answer", job, *args, "--draft", "--json", "--user-quote", quote)
            self.assertFalse(result.get("rejected"), result.get("rejected"))
        self.assertEqual(result["status"], "draft_ready", result.get("message"))
        delivered = Path(result["delivered_draft"])
        self.assertEqual(delivered.parent, self.root)
        self.assertEqual(delivered.name, "template_草稿.docx")
        self.assertTrue((self.root / "源文件快照" / "spec.xlsx").is_file())
        self.assertTrue((self.root / "源文件快照" / "data.xlsx").is_file())

        from docx import Document
        draft = Document(delivered)
        values = [[cell.text for cell in row.cells] for row in draft.tables[0].rows]
        self.assertEqual(values[0][:5], ["参数名称", "测试条件", "极值最小", "极值最大", "单位"])
        self.assertEqual(values[1][:5], ["参考电压VREF", "VDD=3.3V", "1", "5", "V"])
        self.assertEqual(values[2][:5], ["TTL输入高电平电压VIH", "VDD=3.15V", "2", "VDD", "V"])
        self.assertEqual(values[3][:5], ["TTL输入低电平电压VIL", "VDD=3.45V", "GND", "0.8", "V"])
        self.assertEqual(values[2][5:8], ["合格", "合格", "合格"])
        self.assertEqual(values[3][5:8], ["合格", "合格", "合格"])
        self.assertEqual(values[1][5], "1.23")

        with zipfile.ZipFile(delivered) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
            comments = archive.read("word/comments.xml").decode("utf-8")
        self.assertIn('w:type="fixed"', xml)
        self.assertIn("tblCellMar", xml)
        self.assertIn("spec.xlsx", comments)
        self.assertIn("实测数据!A7:I7", comments)

        final = cli(self.root, "final", job, "--draft", delivered, "--template-comments", "drop", "--json")
        self.assertEqual(final["status"], "final_ready", final)
        self.assertEqual([Path(path).suffix for path in final["delivered"]], [".docx"])
        self.assertFalse((self.root / "template_终稿.doc").exists())
        self.assertTrue((self.root / "template_终稿.docx").is_file())

        xlsx = cli(self.root, "final", job, "--draft", delivered, "--format", "xlsx",
                   "--template-comments", "drop", "--json")
        self.assertEqual(xlsx["status"], "final_ready", xlsx)
        self.assertEqual([Path(path).suffix for path in xlsx["delivered"]], [".xlsx"])
        from openpyxl import load_workbook
        book = load_workbook(xlsx["delivered"][0])
        self.assertTrue(any(name.startswith("表") for name in book.sheetnames))


if __name__ == "__main__":
    unittest.main()
