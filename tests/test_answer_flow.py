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

    def test_each_accepted_answer_is_bound_to_its_own_ledger_entry(self):
        result = self.answer("所供规范适用且已核对。已核对原始记录，B.xlsx 的数据属于本批。")
        self.assertNotIn("rejected", result)
        answers = self.job.read("answers.json")
        events = [json.loads(line) for line in Path(self.job.p("decisions.jsonl")).read_text("utf-8").splitlines()]
        from dilib.decisions import answer_binding
        self.assertEqual([item["id"] for item in events[-1]["answers"]], ["Q1", "Q2"])
        for item in events[-1]["answers"]:
            answer = answers[item["key"]]
            self.assertEqual(answer["source"], "agent_relay")
            self.assertEqual(answer["receipt_version"], 2)
            self.assertEqual(item["binding"], answer_binding(answer))

    def test_nothing_is_registered_when_every_answer_lacks_its_reply(self):
        result = self.answer("是")
        self.assertEqual([item["id"] for item in result["rejected"]], ["Q1", "Q2"])
        self.assertIn("没有登记任何回答", result["reason"])
        self.assertFalse(self.job.read("answers.json"))
        self.assertFalse(Path(self.job.p("decisions.jsonl")).exists())

    def test_a_sentence_about_the_program_list_does_not_confirm_the_batch(self):
        # D-001: the request says which file gives the segment order; it says nothing about the batch.
        result = self.answer("本批测试程序清单.csv 是真实执行顺序和别名的依据。")
        self.assertEqual([item["id"] for item in result["rejected"]], ["Q1", "Q2"])
        self.assertIn("没有登记任何回答", result["reason"])
        self.assertFalse(self.job.read("answers.json"))
        self.assertFalse(Path(self.job.p("decisions.jsonl")).exists())


class SourceCheckSuggestionTests(unittest.TestCase):
    MANIFEST_ONLY = "本批测试程序清单.csv 是真实执行顺序和别名的依据，可作为 answer --evidence 附件一次登记。"
    CHECKED = "已核对原始记录，所用测试数据属于本批。"
    QUESTION = [{"id": "Q1", "key": "src:verify:S2", "topic": "来源核对", "question": "请核对本批原始记录", "recommended": 0,
                 "options": [{"label": "缺少本批记录，实测值暂留空", "effect": {"ok": False}},
                             {"label": "已核对原始记录，所用测试数据属于本批", "effect": {"ok": True}}]}]

    @staticmethod
    def job(task):
        return SimpleNamespace(data={"task": task, "target": {"path": os.getcwd()}, "sources": []},
                               read=lambda name, default=None: default, dir=os.getcwd())

    def suggest(self, task):
        from dilib.suggestions import suggest
        return suggest(self.job(task), [dict(q) for q in self.QUESTION])

    def test_manifest_sentence_leaves_the_source_check_to_the_user(self):
        result = self.suggest(self.MANIFEST_ONLY)
        self.assertEqual([item["id"] for item in result["needs_user"]], ["Q1"])
        self.assertEqual(result["suggested_answers"], [])
        self.assertIsNone(result["suggested_args"])

    def test_completion_clause_can_mention_the_manifest_and_measurements(self):
        result = self.suggest("我已逐项核对工作簿，B.xlsx 数据属于本批并与测试程序清单一致。")
        self.assertEqual([(item["id"], item["choice"]) for item in result["suggested_answers"]], [("Q1", 2)])

    def test_review_statement_is_suggested_with_its_sentence(self):
        result = self.suggest(self.MANIFEST_ONLY + self.CHECKED)
        self.assertEqual([(a["id"], a["choice"]) for a in result["suggested_answers"]], [("Q1", 2)])
        self.assertEqual(result["suggested_answers"][0]["basis"], self.CHECKED.rstrip("。"))
        self.assertEqual(result["needs_user"], [])


class ValueReplyScopeTests(unittest.TestCase):
    """A reply about one parameter confirms that parameter only; a convention said for nobody in
    particular holds for all of them."""
    @staticmethod
    def limits(sign):
        return {"kind": "limits", "sign": sign, "unit": "mV"}
    OTHERS = ("VIH", "VIH_Vnorm", "VIL", "VIL_Vnorm", "VTL", "VTL_Vnorm", "VTH+", "VTH+_Vnorm", "VTH-")
    GOLDEN = ("VIH、VIL、DR：1 是通过标志，填“合格”。VTH+、VTH- 按本单位记录惯例填判定；"
              "VTL 的数据是阈值的绝对值，判定时按负值比较。")

    @classmethod
    def names(cls, symbol, *labels):
        from dilib.decisions import value_names
        return value_names("td:interpret:%s:S2:T0.D1:Sheet1" % symbol, {"source_labels": list(labels)})

    def settled(self, key, effect, quote, *labels, choice=2):
        from dilib.decisions import needs_reviewer_reply, value_names
        names = value_names(key, {"source_labels": list(labels)})
        return not needs_reviewer_reply(key, effect, "", quote, refs=("Q7",), choice=choice, names=names, others=self.OTHERS)

    def test_names_come_from_the_key_and_the_source_labels(self):
        self.assertEqual(set(self.names("VTH-", "VTL_Vnorm")), {"VTH-", "VTL_Vnorm", "VTL"})
        self.assertEqual(set(self.names("VIH", "VIH_Vnorm")), {"VIH", "VIH_Vnorm"})

    def test_judgement_without_a_polarity_word_confirms_the_signed_reading(self):
        # The preset reply of the golden sample: the reviewer says "填判定" and nobody says "带符号".
        self.assertTrue(self.settled("td:interpret:VTH+:S2:T0.D1:Sheet1", self.limits("signed"), self.GOLDEN, "VTH+_Vnorm"))

    def test_polarity_is_read_from_the_sentence_about_that_parameter(self):
        self.assertTrue(self.settled("td:interpret_if:9f3a:VTH-:S2:T0.D1:Sheet1", self.limits("negate"), self.GOLDEN, "VTL_Vnorm"))
        for quote in ("VTH- 带符号的原始值与限值比较，填写判定。", "全部与限值比较后填判定。"):
            self.assertFalse(self.settled("td:interpret_if:9f3a:VTH-:S2:T0.D1:Sheet1", self.limits("negate"), quote, "VTL_Vnorm"))
        # Absolute values stated for VTH+ contradict the signed option chosen for it.
        self.assertFalse(self.settled("td:interpret:VTH+:S2:T0.D1:Sheet1", self.limits("signed"),
                                      "VTH+ 的数据是绝对值，与限值比较后填判定。", "VTH+_Vnorm"))

    def test_a_convention_stated_for_another_parameter_does_not_confirm_this_one(self):
        self.assertFalse(self.settled("td:interpret:VTH+:S2:T0.D1:Sheet1", self.limits("signed"),
                                      "VTL 的数据是阈值的绝对值，与限值比较后填判定。", "VTH+_Vnorm"))
        flags = {"kind": "flags", "pass_code": 1}
        self.assertTrue(self.settled("td:interpret:VIH:S2:T0.D1:Sheet1", flags, "VIH：1 表示通过。", "VIH_Vnorm"))
        self.assertFalse(self.settled("td:interpret:DR:S2:T0.D1:Sheet1", flags, "VIH：1 表示通过。"))
        self.assertTrue(self.settled("td:interpret:DR:S2:T0.D1:Sheet1", flags, "0/1 都表示通过标志，1 为通过。"))

    def test_polarities_are_separate_even_in_the_same_sentence(self):
        quote = "VTH+ 用带符号实测值填判定，VTH- 是绝对值，按负值比较填判定。"
        self.assertTrue(self.settled("td:interpret:VTH+:S2", self.limits("signed"), quote))
        self.assertTrue(self.settled("td:interpret:VTH-:S2", self.limits("negate"), quote, "VTL_Vnorm"))
        self.assertFalse(self.settled("td:interpret:VTH+:S2", self.limits("negate"), quote))
        self.assertFalse(self.settled("td:interpret:VTH-:S2", self.limits("signed"), quote, "VTL_Vnorm"))

    def test_conflicting_flags_and_sign_rules_are_rejected(self):
        quote = "VTH+ 用带符号实测值填判定；VTH+ 是绝对值，按负值比较填判定。"
        for sign in ("signed", "negate"):
            self.assertFalse(self.settled("td:interpret:VTH+:S2", self.limits(sign), quote))

    def test_the_hint_names_the_missing_convention(self):
        from dilib.decisions import reply_hint
        self.assertIn("判定", reply_hint("td:interpret:VTH+:S2", self.limits("signed"), qid="Q10", choice=3))
        self.assertIn("绝对值", reply_hint("td:interpret:VTH-:S2", self.limits("negate"), qid="Q8", choice=4))
        self.assertIn("1 表示通过", reply_hint("td:interpret:VIH:S2", {"kind": "flags", "pass_code": 1}, qid="Q9", choice=2))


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

    @staticmethod
    def id_of(form):
        return form["question"].split(" ", 1)[0]

    def test_default_draft_leaves_out_follow_ups_of_an_unconfirmed_source_check(self):
        # The recommended choice of a source check is "not confirmed". Its follow-ups then have no
        # effect, so they must not be reported as questions answered by default.
        first = self.call("run", "--json", "-t", "模板.docx", "-s", "详细规范.docx", "-s", "测量表.xlsx", "--task", self.task)
        gate = next(iter(first["question_groups"]))
        self.assertTrue(first["question_groups"][gate])
        job = Path(first["job"])
        result = self.call("draft", job, "--defaults", "--user-quote", "同意全部按推荐默认处理", "--json")
        self.assertEqual(result["status"], "draft_ready")
        defaults = [item["key"] for item in json.loads((job / "job.json").read_text("utf-8"))["unverified"][Path(result["draft"]).name]
                    if item.get("kind") == "default"]
        keys = {q["id"]: q["key"] for q in json.loads((job / "questions.json").read_text("utf-8"))}
        self.assertEqual(defaults, [keys[gate]])

    def test_preview_answers_survive_confirming_the_assumed_source_choice(self):
        first = self.call("run", "--json", "-t", "模板.docx", "-s", "详细规范.docx", "-s", "测量表.xlsx", "--task", self.task)
        gate = next(iter(first["question_groups"]))
        children = first["question_groups"][gate]
        self.assertTrue(children)
        job = Path(first["job"])
        picks = ["%s=1" % self.id_of(form)
                 for form in first["all_questions"] if self.id_of(form) in children]
        self.assertTrue(picks)
        partial = self.call("answer", job, *picks, "--json",
                            "--user-quote", "已核对原始记录，所用测试数据属于本批；其余按推荐。")
        self.assertEqual(partial["status"], "needs_answers", partial)
        self.assertIn(gate, {self.id_of(form) for form in partial["all_questions"]})
        confirmed = self.call("answer", job, "%s=2" % gate, "--user-quote",
                              "已核对原始记录，所用测试数据属于本批。", "--json")
        asked = {self.id_of(form) for form in confirmed.get("all_questions", [])}
        self.assertFalse(asked & set(children), "preview answers given for the assumed positive choice must survive")

    def test_follow_up_answers_are_asked_again_when_the_source_check_changes(self):
        first = self.call("run", "--json", "-t", "模板.docx", "-s", "详细规范.docx", "-s", "测量表.xlsx", "--task", self.task)
        gate = next(iter(first["question_groups"]))
        children = first["question_groups"][gate]
        self.assertTrue(children)
        job = Path(first["job"])
        picks = ["%s=%d" % (self.id_of(form), int(form["options"][0]["description"][2:])) for form in first["all_questions"]
                 if self.id_of(form) in children]
        # Round 1: the check is answered "no record" while every follow-up is answered "leave blank".
        kept = self.call("answer", job, "%s=1" % gate, *picks, "--user-quote", "本批记录还没找到，先全部留空。", "--json")
        self.assertEqual((kept["status"], kept["pending"]), ("planned", 0))
        # Round 2: the check is confirmed. The earlier "leave blank" answers were given under another
        # answer to the check and take effect silently unless they are asked again.
        result = self.call("answer", job, "%s=2" % gate, "--user-quote", "已核对原始记录，所用测试数据属于本批。", "--json")
        self.assertEqual(result["status"], "needs_answers")
        asked = {self.id_of(form) for form in result["all_questions"]}
        self.assertTrue(set(children) <= asked, (sorted(set(children) - asked)))
        self.assertEqual(set(result.get("reconfirm") or []), set(children))
        self.assertIn("重新确认", result["reason"])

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


class GroupedFollowUpTests(unittest.TestCase):
    @staticmethod
    def job():
        return SimpleNamespace(dir=os.getcwd(), p=lambda name: name, data={"task": "", "target": {"path": ""}, "sources": []},
                               read=lambda name, default=None: default)

    @staticmethod
    def question(qid, key, topic, **extra):
        return dict(extra, id=qid, key=key, topic=topic, question="请核对" + topic, recommended=0,
                    options=[{"label": "留空", "effect": {}}, {"label": "已核对", "effect": {}}])

    def test_follow_ups_name_every_pending_check_they_depend_on(self):
        from dilib.workflow import plan_result
        gates = [self.question("Q1", "src:spec:A,B", "规范适用"), self.question("Q2", "src:verify:S2", "来源核对")]
        child = self.question("Q3", "td:units:x", "测量单位", conditional_on="src:verify:S2",
                              requires=["src:spec:A,B", "src:verify:S2"], preview=True)
        shown = plan_result(self.job(), {"questions": gates + [child]})["all_questions"][2]["question"]
        self.assertTrue(shown.startswith("Q3 （Q1、Q2 确认后生效，可一并回答）"), shown)
        # Once the specification check is answered, only the source check is named.
        gates[0]["answered"] = True
        shown = plan_result(self.job(), {"questions": gates + [child]})["all_questions"][1]["question"]
        self.assertTrue(shown.startswith("Q3 （Q2 确认后生效，可一并回答）"), shown)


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
