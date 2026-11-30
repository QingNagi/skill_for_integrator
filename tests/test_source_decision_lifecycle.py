"""Exercise the draft and signature lifecycle of source-scoped measurement decisions."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_open_issues import HAVE_OFFICE_LIBS, SINGLE, TASK, build_case, cli
from dilib import cli as application, testdata
from dilib.common import DIError, ReviewBlocked
from dilib.decisions import inactive_decision, verify_receipts
from dilib.job import Job


class ConditionHeaderRules(unittest.TestCase):
    def test_header_aliases_and_custom_vocabulary(self):
        def metadata(header, rules):
            return testdata.detect_layout({"rows": [["测试项", header, "11", "22"]]}, rules)[3]

        for header in ("工况", "试验工况", "测试工况", "试验条件", "ＣＯＮＤＩＴＩＯＮ"):
            with self.subTest(header=header):
                self.assertEqual(metadata(header, {}), {1: "condition"})
        self.assertEqual(metadata("ＢＩＡＳ", {"condition_headers": ["Bias"]}), {1: "condition"})
        self.assertEqual(metadata("工况", {"condition_headers": []}), {})
        with self.assertRaises(DIError):
            testdata.validate_rules({"condition_headers": [" "]})
        with self.assertRaises(DIError):
            testdata.validate_rules({"condition_headers": "Condition"})

    def test_only_questions_owned_by_the_excluded_source_become_inactive(self):
        answers = {"src:verify:S2": {"effect": {"ok": False}}}
        for key in ("td:cond:S2:S1", "td:sheet:S2:T1", "td:interpret_if:abc:VREF:S2:T1:S1",
                    "td:samplemap:S2:T1:S1", "td:duplicate:S2:T1:S1:11"):
            self.assertTrue(inactive_decision(key, answers), key)
        for key in ("src:verify:S2", "td:source", "td:cond:S1:S2", "td:samplemap:S1:T1:S2",
                    "td:interpret:S2:S1:T1:S2", "td:duplicate:T1:11"):
            self.assertFalse(inactive_decision(key, answers), key)
        spec = {"src:spec:S1": {"effect": {"applicable": False}}}
        self.assertTrue(inactive_decision("td:samplemap:S1:T1:sheet", spec))
        self.assertFalse(inactive_decision("td:source", spec))
        self.assertFalse(inactive_decision("td:duplicate:T1:11", spec))
        self.assertFalse(inactive_decision("td:cond:S2:sheet", {"src:verify:S2": {"effect": {"ok": False}, "default": True}}))

    def test_single_suffix_case_variants_do_not_admit_an_unmarked_measurement(self):
        sheet = {"name": "sheet", "rows": [["测试项", "工况", "11"],
                                          ["VREF_Vnorm", "中间电压", 1],
                                          ["VHOLD_VNORM", "中间电压", 2],
                                          ["FCLK", "", 3]]}
        targets = [{"row": i, "sym": name} for i, name in enumerate(("VREF", "VHOLD", "FCLK"))]
        for rules in ({}, {"cond_keep": "Vnorm"}):
            with self.subTest(rules=rules):
                result = testdata.build(testdata.parse_sheet(sheet, rules), targets, rules, {}, {})
                keys = {question["key"] for question in result["questions"]}
                self.assertNotIn("td:cond", keys)
                self.assertIn("td:no_suffix", keys)
                self.assertEqual([result["fills"][i]["11"]["value"] for i in (0, 1)], ["1", "2"])
                self.assertFalse(result["fills"].get(2, {}).get("11"))


@unittest.skipUnless(HAVE_OFFICE_LIBS, "fixture generators")
class SourceDecisionLifecycle(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    @staticmethod
    def measurements(draft):
        from docx import Document
        return [cell.text for row in Document(draft).tables[0].rows[2:] for cell in row.cells[5:]]

    @staticmethod
    def relay(job, choices):
        return cli(job.dir, "answer", job.dir, *choices, "--draft", "--json", "--user-quote", "，".join(choices))

    def test_switch_exclusion_after_approval_and_check_receipts_and_signatures(self):
        from openpyxl import load_workbook
        book = build_case(self.root / "case", SINGLE, sheet="QA7319_B780")
        workbook = load_workbook(book)
        workbook.active["D1"], workbook.active["E1"] = "33", "44"
        workbook.save(book)
        workbook.close()
        start = cli(book.parent, "run", "--draft", "--json", "-t", "template.docx", "-s", "spec.docx",
                    "-s", book.name, "--task-file", "task.txt")
        job = Job(start["job"])
        questions = job.read("questions.json")
        gate = next(q for q in questions if q["key"].startswith("src:verify:"))
        mapping = next(q for q in questions if q["key"].startswith("td:samplemap:"))
        approved = self.relay(job, [gate["id"] + "=2", mapping["id"] + "=2"])
        values = ["1.23", "2.56", "3.2", "4.3"]
        self.assertEqual(approved["status"], "draft_ready", approved)
        self.assertEqual(self.measurements(approved["draft"]), values)
        fp = job.fingerprint(files_only=True)
        with self.assertRaisesRegex(ReviewBlocked, "td:samplemap"):
            verify_receipts(Job(job.dir), Path(approved["draft"]).name, fp, require_signed=True)

        excluded = self.relay(job, [gate["id"] + "=1"])
        self.assertEqual(excluded["status"], "draft_ready", excluded)
        self.assertEqual(self.measurements(excluded["draft"]), [""] * 4)
        self.assertIn("审核人确认缺少本批记录", Path(excluded["report"]).read_text("utf-8"))
        excluded_draft = Path(excluded["draft"]).name
        audit = verify_receipts(Job(job.dir), excluded_draft, fp)
        self.assertEqual([row["key"] for row in audit if row.get("inactive")], [mapping["key"]])
        with self.assertRaises(ReviewBlocked) as unsigned:
            verify_receipts(Job(job.dir), excluded_draft, fp, require_signed=True)
        self.assertIn(gate["key"], str(unsigned.exception))
        self.assertNotIn(mapping["key"], str(unsigned.exception))
        with patch("sys.stdin", io.StringIO("1\n")) as stdin, patch.object(stdin, "isatty", return_value=True), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(application.main(["confirm", job.dir]), 0)
        verify_receipts(Job(job.dir), excluded_draft, fp, require_signed=True)
        prior = job.read("answers.json")
        tampered = {**prior, mapping["key"]: {**prior[mapping["key"]], "user_quote": "篡改原话"}}
        job.write("answers.json", tampered)
        with self.assertRaisesRegex(ReviewBlocked, "决定记录与.+samplemap"):
            verify_receipts(Job(job.dir), excluded_draft, fp, require_signed=True)
        job.write("answers.json", prior)

        restored = self.relay(job, [gate["id"] + "=2"])
        if restored["status"] == "needs_answers":
            matches = [q for q in job.read("questions.json") if q["key"] == mapping["key"]]
            self.assertEqual(len(matches), 1)
            restored = self.relay(job, [matches[0]["id"] + "=2"])
        self.assertEqual(restored["status"], "draft_ready", restored)
        self.assertEqual(self.measurements(restored["draft"]), values)
        with self.assertRaisesRegex(ReviewBlocked, "td:samplemap"):
            verify_receipts(Job(job.dir), Path(restored["draft"]).name, fp, require_signed=True)

    def test_batch_excludes_only_the_mismatched_job(self):
        different = build_case(self.root / "异批", SINGLE + [["VREF_Vmin", "最低电压", "V", 1.1, 2.4]],
                               sheet="QA7319_B780")
        same = build_case(self.root / "本批", SINGLE)
        listing = self.root / "清单.json"
        listing.write_text(json.dumps([{"target": str(book.parent / "template.docx"),
                                        "sources": [str(book.parent / "spec.docx"), str(book)], "task": TASK}
                                       for book in (different, same)], ensure_ascii=False), encoding="utf-8")
        first = cli(self.root, "batch", "run", listing, "--out", self.root / "输出", "--draft", "--json")
        self.assertEqual(first["status"], "needs_answers", first)
        check = next(q["id"] for q in json.loads(Path(first["batch"]).read_text("utf-8"))["questions"]
                     if "请核对本批原始记录" in q["question"])
        done = cli(self.root, "batch", "answer", first["batch"], check + "=1", "--user-quote", "缺少本批记录，实测留空。",
                   "--draft", "--json")
        self.assertEqual(done["status"], "draft_ready", done)
        self.assertEqual(self.measurements(done["jobs"][0]["draft"]), [""] * 4)
        self.assertEqual(self.measurements(done["jobs"][1]["draft"]), ["1.23", "2.56", "3.2", "4.3"])


if __name__ == "__main__":
    unittest.main()
