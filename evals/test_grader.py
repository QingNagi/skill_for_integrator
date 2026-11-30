"""Exercise the Tier 3 grading contract with synthetic Word drafts."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from functools import partial
from pathlib import Path

from grader import score_artifacts
from prepare import compare_cells, prepare, storage_path
from docx import Document

grade = partial(score_artifacts, compare=compare_cells)


class Tier3GraderTests(unittest.TestCase):
    def test_delivery_copy_and_internal_version_count_as_one_draft(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            delivered = output / "模板_草稿.docx"
            doc = Document()
            table = doc.add_table(rows=3, cols=7)
            table.cell(2, 5).text = "93~94"
            doc.save(delivered)
            case = {"expected_skill": "traced-template-fill", "cell_answers": [["93~94", ""]]}

            task = output / "整合输出" / "模板_20261130-105541"
            version = task / "草稿" / "模板_草稿_v1.docx"
            version.parent.mkdir(parents=True)
            shutil.copyfile(delivered, version)
            manifest = task / "job.json"
            manifest.write_text(json.dumps({
                "delivery": "workspace", "delivery_versions": {delivered.name: version.name},
            }), encoding="utf-8")

            result = grade(case, output)
            self.assertEqual(result["overall"], 1)
            self.assertTrue(all(value == 1 for value in result["custom_metrics"].values()))

            table.cell(2, 5).text = "97~99"
            doc.save(version)
            self.assertEqual(grade(case, output)["overall"], 0)

    def test_two_delivered_drafts_fail_even_with_identical_contents(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            draft = output / "模板A_草稿.docx"
            other_draft = output / "模板B_草稿.docx"
            doc = Document()
            table = doc.add_table(rows=3, cols=6)
            table.cell(2, 5).text = "93~94"
            doc.save(draft)
            shutil.copyfile(draft, other_draft)
            case = {"expected_skill": "traced-template-fill", "cell_answers": [["93~94"]]}

            result = grade(case, output)
            self.assertEqual(result["overall"], 0)
            self.assertEqual(result["details"]["word_cells"]["reason"], "Expected exactly one delivered Word draft.")

    def test_staged_cases_and_word_grading(self):
        root = storage_path(Path(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, root)
        skill = root / "traced-template-fill"
        cases = prepare(skill)["evals"]
        self.assertEqual(len(cases), 13)
        self.assertEqual(len({case["id"] for case in cases}), 13)
        self.assertTrue(all(case["files"] == [f"evals/files/{case['id']}"] for case in cases[:-1]))
        self.assertEqual(sum(case["expected_skill"] is None for case in cases), 1)
        for case in cases[:-1]:
            with self.subTest(case=case["id"]):
                self.assertIn(f"input/{case['id']}/", case["prompt"])
                self.assertIn("工作区的 output/", case["prompt"])
                self.assertNotIn("/workspace/", case["prompt"])
                if "spec_answers" not in case:
                    self.assertIn("缺少段序依据的实测值留空", case["prompt"])
                    self.assertIn("重复测量混有失败状态时", case["prompt"])
                self.assertNotIn("封存的实测格对照", case["prompt"])
                self.assertIn("封存的实测格对照", case["expected_output"])
        missing_reference = next(case for case in cases if case["id"] == "missing-reference-voltage")
        self.assertIn("2#、3#、4#、5#、1#", missing_reference["expected_output"])
        self.assertIn("RIN = 84~85、留空、93~94、97~99、81~82", missing_reference["expected_output"])
        self.assertIn("VREF = 留空、留空、留空、留空、留空", missing_reference["expected_output"])
        fixtures = skill / "evals" / "files"
        for case_id, identity in (("deep-source-voltages", "DEMO4100 L120"),
                                  ("deep-source-ranges", "DEMO4102 L122")):
            book, = (fixtures / case_id).rglob("*.xlsx")
            self.assertTrue(book.name.startswith(identity + " "))
            self.assertEqual(len(book.name.encode("utf-8")), 254)
            self.assertGreater(len(str(book.relative_to(fixtures)).encode("utf-16-le")) // 2, 259)
        case = cases[0]
        doc = Document(fixtures / case["id"] / "模板.docx")
        for row, wants in zip(doc.tables[0].rows[2:], case["cell_answers"]):
            for cell, want in zip(row.cells[5:], wants):
                cell.text = want

        output = root / "output"
        output.mkdir()
        self.assertEqual(grade(case, output)["overall"], 0)
        draft = output / "成稿.docx"
        doc.save(draft)
        for directory in (".原始", "源文件快照"):
            companion = output / directory / "成稿.docx"
            companion.parent.mkdir()
            shutil.copyfile(draft, companion)
        self.assertEqual(grade(case, output)["overall"], 1)
        verifier = root / "verifier"
        verifier.mkdir()
        entry = skill / "evals" / "entry.json"
        entry.write_text(json.dumps(dict(case, agent_workdir=str(root / "container-workspace"))), encoding="utf-8")
        env = dict(os.environ, HARBOR_WORKSPACE_DIR=str(root), HARBOR_TESTS_DIR=str(entry.parent),
                   HARBOR_VERIFIER_DIR=str(verifier))
        subprocess.run([sys.executable, "-B", str(entry.with_name("grader.py"))], env=env, check=True)
        self.assertEqual(json.loads((verifier / "reward.json").read_text(encoding="utf-8"))["overall"], 1)
        doc.tables[0].rows[3].cells[5].text = "123"
        doc.save(draft)
        reward = grade(case, output)
        self.assertLess(reward["overall"], 1)
        self.assertLess(reward["custom_metrics"]["required_blank_cells"], 1)
        for special in [case for case in cases if "spec_answers" in case]:
            with self.subTest(case=special["id"]):
                doc = Document(fixtures / special["id"] / "模板.docx")
                doc.save(draft)
                self.assertEqual(grade(special, output)["overall"], 0)
                for row, spec_values, readings in zip(doc.tables[0].rows[2:], special["spec_answers"], special["cell_answers"]):
                    for cell, wanted in zip(row.cells[2:], spec_values + readings):
                        cell.text = wanted
                doc.save(draft)
                self.assertEqual(grade(special, output)["overall"], 1)
                doc.tables[0].rows[2].cells[5].text = "999"
                doc.save(draft)
                self.assertLess(grade(special, output)["overall"], 1)
        self.assertEqual(grade(cases[-1], output)["overall"], 0)
        shutil.rmtree(output)
        self.assertEqual(grade(cases[-1], output)["overall"], 1)


if __name__ == "__main__":
    unittest.main()
