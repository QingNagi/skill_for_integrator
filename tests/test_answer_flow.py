"""1.4.0 answer flow: one-round questions, suggestions quoted from the request, per-question
registration, self-contained delivery, aligned readback, file details and the cmd installer."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from test_selfcheck import make_docx
from dilib import cli
from dilib.job import Job

REPO = Path(__file__).resolve().parents[1]
HAVE_OFFICE_LIBS = all(importlib.util.find_spec(name) for name in ("docx", "openpyxl"))


def invoke(*args):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        rc = cli.main([str(arg) for arg in args])
    return rc, output.getvalue()


class CopiedRequestTests(unittest.TestCase):
    TASK = ("已核对型号、批号、样品号和本批详细规范的适用性。仅采用中间电压（标称）数据。"
            "未知别名、缺少段序、工况不符、量纲冲突的实测值留空。以表中实测单位为准，兼容的 SI 单位换算后填写。")

    def test_copied_sentence_settles_only_the_decision_it_states(self):
        from dilib.decisions import needs_reviewer_reply
        blank = {"map": None}
        self.assertFalse(needs_reviewer_reply("td:map:TA_TB_PAD", blank, self.TASK,
                                              "未知别名、缺少段序、工况不符、量纲冲突的实测值留空。", requires_program=True))
        self.assertTrue(needs_reviewer_reply("td:map:TA_TB_PAD", blank, self.TASK, "仅采用中间电压（标称）数据。",
                                             requires_program=True))
        self.assertFalse(needs_reviewer_reply("td:units:x", {"units": {"VRAW": "mV"}}, self.TASK,
                                              "以表中实测单位为准，兼容的 SI 单位换算后填写。"))
        # A sentence about conditions that do not match is no confirmation that they match.
        for quote in ("未知别名、缺少段序、工况不符、量纲冲突的实测值留空。", "仅采用中间电压（标称）数据。"):
            self.assertTrue(needs_reviewer_reply("td:conditions:x", {"conditions": {"VX": "中间电压"}}, self.TASK, quote))

    def test_hint_names_what_is_missing(self):
        from dilib.decisions import reply_hint
        hint = reply_hint("td:map:TA_TB_PAD", {"map": None}, requires_program=True, qid="Q7", choice=1)
        self.assertIn("段序", hint)
        self.assertIn("“Q7 选 1”", hint)
        self.assertIn("属于本批", reply_hint("src:verify:S2", {"ok": True}))


class PartialRegistrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        target, source = root / "test.docx", root / "source.docx"
        make_docx(target)
        make_docx(source)
        self.job = Job.create(str(target), [str(source)], out_root=temp.name, name="job")
        self.job.data["task"] = "将 N1 详细规范中的电特性填写进验证记录；再将 B.xlsx 测试结果填入验证记录。"
        self.job.save()
        qs = []
        for ix, (key, prop) in enumerate((("src:spec:N1,N2", "applicable"), ("src:verify:S2", "ok")), 1):
            qs.append({"id": "Q%d" % ix, "key": key, "topic": "来源核对", "question": "请核对依据",
                       "options": [{"label": "留空", "effect": {prop: False}}, {"label": "确认", "effect": {prop: True}}],
                       "input_fp": self.job.fingerprint(), "recommended": 0, "answered": False})
        self.job.write("questions.json", qs)

    def answer(self, quote):
        rc, text = invoke("answer", self.job.dir, "Q1=2", "Q2=2", "--user-quote", quote, "--json")
        self.assertEqual(rc, 0, text)
        return json.loads(text.strip().splitlines()[-1])

    def test_valid_answers_are_registered_and_the_rest_named(self):
        result = self.answer("已确认所供规范适用于本任务；请把 B.xlsx 的数据填入记录。")
        self.assertEqual([item["id"] for item in result["rejected"]], ["Q2"])
        self.assertEqual(result["accepted"], ["Q1"])
        self.assertIn("属于本批", result["rejected"][0]["missing"])
        self.assertIn("其余回答已登记", result["reason"])
        self.assertEqual(set(self.job.read("answers.json")), {"src:spec:N1,N2"})
        ledger = Path(self.job.p("decisions.jsonl")).read_text("utf-8")
        self.assertIn('"Q1"', ledger)
        self.assertNotIn('"Q2"', ledger)

    def test_nothing_is_registered_when_every_answer_lacks_its_reply(self):
        result = self.answer("是")
        self.assertEqual([item["id"] for item in result["rejected"]], ["Q1", "Q2"])
        self.assertIn("没有登记任何回答", result["reason"])
        self.assertFalse(self.job.read("answers.json"))
        self.assertFalse(Path(self.job.p("decisions.jsonl")).exists())


@unittest.skipUnless(HAVE_OFFICE_LIBS, "python-docx 和 openpyxl 用于生成盲测题")
class BlindCaseFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(REPO / "qa"))
        import blind_variants
        cls.bv = blind_variants
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        blind_variants.generate(root / "public", root / "vault", 20261128, 1)
        cls.case = root / "public" / "case-01"
        cls.key = blind_variants.read_key(root / "vault" / "case-01.json", root / "vault" / "case-01.sha256")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.work, True)
        shutil.copytree(self.case, self.work / "case")
        previous = os.getcwd()
        os.chdir(self.work / "case")
        self.addCleanup(os.chdir, previous)
        patcher = mock.patch.dict(os.environ, {"DI_USER_DATA_DIR": str(self.work / "user-data")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.task = (self.work / "case" / "委托.md").read_text("utf-8")

    def call(self, *args):
        rc, text = invoke(*args)
        self.assertEqual(rc, 0, text[-2000:])
        return json.loads(text.strip().splitlines()[-1])

    @staticmethod
    def with_user_choices(result):
        args = list(result["suggested_args"])
        cut = args.index("--user-quote")
        args[cut:cut] = ["%s=%d" % (item["id"], item["recommended"]) for item in result["needs_user"]]
        return args

    def test_first_round_lists_follow_ups_and_one_answer_delivers(self):
        first = self.call("run", "--draft", "--json", "-t", "模板.docx", "-s", "详细规范.docx", "-s", "测量表.xlsx",
                          "--task", self.task, "--evidence", "本批测试程序清单.csv")
        self.assertEqual(first["status"], "needs_answers")
        self.assertEqual(list(first["question_groups"]), ["Q1"])
        self.assertEqual(first["pending"], 1 + len(first["question_groups"]["Q1"]))
        self.assertTrue(any("Q1 确认后生效" in form["question"] for form in first["all_questions"]))
        suggested = {item["id"]: item for item in first["suggested_answers"]}
        self.assertEqual(suggested["Q1"]["choice"], 2)
        self.assertTrue(all(item["basis"] in self.task for item in first["suggested_answers"]))
        result = self.call(*self.with_user_choices(first))
        self.assertEqual(result["status"], "draft_ready")
        self.assertTrue(result["task_complete"])
        self.assertNotIn("rejected", result)
        self.assertIn(result["draft"], result["message"])
        self.assertIn("mA", {item.get("unit") for item in result["review_items"]})
        self.assertTrue(all("测试条件" in item["source_text"] for item in result["review_excerpts"]))
        score = self.bv.metrics(self.key, Path(result["draft"]))
        self.assertEqual((score["correct_fills"], score["wrong_fills"], score["missed_fills"]), (18, 0, 0))

    def test_batch_rows_keep_facts_and_the_batch_gets_one_command(self):
        manifest = self.work / "case" / "清单.json"
        manifest.write_text(json.dumps([{"target": "模板.docx", "sources": ["详细规范.docx", "测量表.xlsx"]}],
                                       ensure_ascii=False), "utf-8")
        first = self.call("batch", "run", manifest, "--task", self.task, "--draft", "--json")
        self.assertEqual(first["status"], "needs_answers")
        self.assertNotIn("next_action", first["jobs"][0])
        self.assertEqual(first["suggested_args"][:2], ["batch", "answer"])
        self.assertIn("--evidence", first["suggested_args"])
        result = self.call(*self.with_user_choices(first))
        self.assertEqual((result["status"], result["next_action"]), ("draft_ready", "deliver_drafts"))
        self.assertTrue(result["task_complete"])
        row = result["jobs"][0]
        self.assertNotIn("next_action", row)
        self.assertTrue(row["review_required"])
        self.assertIn("核对：", Path(result["delivery_report"]).read_text("utf-8"))


class ReadbackAlignmentTests(unittest.TestCase):
    @unittest.skipUnless(HAVE_OFFICE_LIBS, "python-docx 用于生成模板与草稿")
    def test_inserted_section_shifts_ids_but_cells_and_excerpts_are_read_back(self):
        from docx import Document
        from dilib import verify
        from dilib.content import Model
        from dilib.read_docx import DocxReader
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)

        def build(path, inserted, value):
            doc = Document()
            doc.add_paragraph("1 概述")
            if inserted:
                doc.add_paragraph("（1）测试条件")
                doc.add_paragraph("环境温度 25℃。")
                doc.add_table(rows=1, cols=1).cell(0, 0).text = "插入的表"
            table = doc.add_table(rows=2, cols=2)
            for (r, c), text in {(0, 0): "参数", (0, 1): "值", (1, 0): "VREF", (1, 1): value}.items():
                table.cell(r, c).text = text
            doc.save(path)
        build(root / "template.docx", False, "")
        build(root / "draft.docx", True, "1.25")
        build(root / "lost.docx", False, "1.25")
        template = Model(DocxReader(str(root / "template.docx")).read(), "T")
        anchor = next(b["id"] for b in template.m["blocks"] if b["t"] == "p" and b["text"] == "1 概述")
        plan = {"report": {}, "ops": [
            {"op": "set_cell", "cell": "T0.R1.C1", "runs": [["1.25", ""]]},
            {"op": "insert_section", "anchor": anchor, "requirement": "测试条件", "items": [{"group": [
                {"type": "subheading", "text": "测试条件"},
                {"type": "para", "runs": [["环境温度 25℃。", ""]]},
                {"type": "table", "table": "T0", "alias": "S1"}]}]}]}
        res = {"items": [], "checked": 0, "skipped": [], "notes": []}
        verify._readback(plan, str(root / "draft.docx"), res, template)
        self.assertEqual(res["items"], [])
        self.assertEqual(res["readback"], 4)
        self.assertTrue(any("对齐" in note for note in res["notes"]))
        res = {"items": [], "checked": 0, "skipped": [], "notes": []}
        verify._readback(plan, str(root / "lost.docx"), res, template)
        self.assertTrue(any("摘录内容在草稿中没有找到" in item["detail"] for item in res["items"]))


class PlannerVocabularyTests(unittest.TestCase):
    def test_book_title_names_the_document_and_its_title_is_not_a_section(self):
        from dilib.planner import Planner
        blocks = [{"t": "p", "id": "P0", "text": "VX8551 测试规程"}, {"t": "p", "id": "P1", "text": "3 测试条件"},
                  {"t": "p", "id": "P2", "text": "环境温度 25℃。"}]
        sections = [{"id": "H0", "title": "VX8551 测试规程", "blocks": ["P1", "P2"], "depth": 0},
                    {"id": "H1", "title": "3 测试条件", "blocks": ["P2"], "depth": 1}]
        model = SimpleNamespace(m={"type": "docx", "title": "VX8551 测试规程", "name": "VX8551测试规程.docx", "blocks": blocks},
                                sections=lambda: sections)
        planner = Planner.__new__(Planner)
        planner.src = {"S1": model}
        clause, = planner.parse_requirement("摘录《VX8551测试规程》中的测试条件")
        self.assertEqual(clause["alias"], "S1")
        self.assertEqual(clause["keywords"], ["测试条件"])
        self.assertEqual(planner.find_in("S1", "测试条件")["sec"], "H1")
        self.assertIsNone(planner.find_in("S1", "测试规程"))


class FindDetailsTests(unittest.TestCase):
    def test_same_name_files_show_digest_and_version_marks(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        for folder, data in (("甲", b"one"), ("乙", b"two"), ("丙", b"one")):
            (root / folder).mkdir()
            (root / folder / "规范V1.2.csv").write_bytes(data)
        rc, text = invoke("find", "规范V1.2.csv", "--exact", "--dir", root)
        self.assertEqual(rc, 0)
        self.assertEqual(text.count("SHA-256 "), 3)
        self.assertIn("文件名版本标记 V1.2", text)
        self.assertIn("内容不同", text)


class CmdInstallerTests(unittest.TestCase):
    def test_release_includes_a_crlf_cmd_wrapper_for_install_ps1(self):
        sys.path.insert(0, str(REPO / "tools"))
        import build_offline_bundle
        stage = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, stage, True)
        scripts = {path.name: path for path in build_offline_bundle.installers(stage, "test")}
        self.assertIn("install.cmd", scripts)
        data = scripts["install.cmd"].read_bytes()
        self.assertIn(b'"%~dp0install.ps1" %*', data)
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
        data.decode("ascii")


if __name__ == "__main__":
    unittest.main()
