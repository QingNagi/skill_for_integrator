"""Compare the same deliverable at ordinary and deeply nested workspace paths."""
import contextlib
import io
import json
import os
from pathlib import Path
import random
import re
import shutil
import sys
import tempfile
import unittest
from urllib.parse import unquote
import zipfile
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "traced-template-fill" / "scripts"))
from dilib.cli import main
from dilib.common import extended_path, read_json, write_json
from dilib.job import Job, DOC_TYPES
from test_selfcheck import COMMENTS, doc_xml, make_docx


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class PathIndependenceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ttf_paths_"))
        self.addCleanup(shutil.rmtree, extended_path(self.root))

    def invoke(self, *args):
        log, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(err):
            code = main(list(map(str, args)))
        self.assertEqual(code, 0, log.getvalue() + err.getvalue())
        return log.getvalue()

    def test_active_reader_types_are_discoverable(self):
        self.assertTrue({".ods", ".xlsb", ".ett", ".dot", ".wpt", ".mht", ".dotx"} <= DOC_TYPES)

    def test_atomic_json_at_extended_path(self):
        parent = self.root
        for _ in range(8):
            parent /= "层𠀀[数据]" * 8
        entry = parent / "记录.json"
        write_json(entry, {"值": "核对"})
        self.assertEqual(read_json(entry), {"值": "核对"})

    def test_generated_name_keeps_suffix_and_distinguishes_unicode_names(self):
        from dilib.names import fit_name, units
        stem = "本文档𠀀" * 90
        first = fit_name(stem + "甲", "_草稿_v11.docx")
        second = fit_name(stem + "乙", "_草稿_v11.docx")
        self.assertLessEqual(units(first), 200)
        self.assertLessEqual(len(first.encode("utf-8")), 240)
        self.assertTrue(first.endswith("_草稿_v11.docx"))
        self.assertNotEqual(first, second)
        self.assertEqual(first, fit_name(stem + "甲", "_草稿_v11.docx"))
        self.assertRegex(fit_name("CON.foo", ".docx"), r"(?i)^(?!con\.)")
        self.assertNotRegex(fit_name("a:b?c  ", ".docx"), r'[<>:"/\\|?*]')
        randomizer = random.Random(143)
        for _ in range(30):
            original = "".join(randomizer.choices("abcd汉字𠀀😀%#;?", k=randomizer.randrange(1, 800)))
            result = fit_name(original, "_终稿.docx")
            self.assertTrue(result.endswith("_终稿.docx"))
            self.assertLessEqual(units(result), 200)
            self.assertLessEqual(len(result.encode("utf-8")), 240)

    def test_long_workspace_produces_equivalent_draft_final_and_resolvable_links(self):
        heading = '<w:pPr><w:outlineLvl w:val="0"/></w:pPr>'
        template = self.root / "fixture.docx"
        source = self.root / "source.docx"
        annotated = ('<w:p>' + heading + '<w:commentRangeStart w:id="0"/><w:r><w:t>一、交接记录</w:t></w:r>'
                     '<w:commentRangeEnd w:id="0"/><w:r><w:commentReference w:id="0"/></w:r></w:p><w:p/>')
        paragraph = ('<w:p>' + heading + '<w:r><w:t>1 项目背景</w:t></w:r></w:p>'
                     '<w:p><w:r><w:t>TRACEVOLT 17.8 V 交接。</w:t></w:r></w:p>')
        make_docx(template, {"word/document.xml": doc_xml(annotated),
                             "word/comments.xml": COMMENTS.replace("note", "研制任务书中的项目背景")})
        make_docx(source, {"word/document.xml": doc_xml(paragraph)})
        baseline = None
        for depth in ((0, 8, 26, 82) if os.name == "nt" else (0, 8, 26)):
            work = self.root / ("短项目" if not depth else "深项目-%d" % depth)
            for _ in range(depth):
                work /= ("层𠀀 [数据]" * 8)
            incoming = work / "来件 [批]"
            extended_path(incoming).mkdir(parents=True)
            # Input is valid on both filesystems. Adding the draft suffix would make it too long.
            target = incoming / (("版本𠀀" * 23) + "详细模板甲乙.docx")
            self.assertEqual(len(target.name.encode("utf-8")), 253)
            material = incoming / "研制任务书 #1.docx"
            shutil.copyfile(template, extended_path(target))
            shutil.copyfile(source, extended_path(material))
            out = work / "整合输出"
            self.invoke("run", "--draft", "-t", target, "-s", incoming, "--name", "交付", "--out", out,
                        "--task", "按批注摘录《研制任务书 #1》的项目背景")
            job = Job(out / "交付")
            self.assertEqual(job.data["sources"][0]["path"], str(material))
            self.assertNotIn("\\\\?\\", json.dumps(job.data, ensure_ascii=False))
            draft, = job.drafts()
            self.assertTrue(extended_path(draft).is_file())
            self.assertTrue(extended_path(job.p("审核报告.md")).is_file())
            if os.name == "nt" and depth:
                self.assertTrue(job.data["path_warnings"])
                self.assertIn("交付路径提示", extended_path(job.p("审核报告.md")).read_text(encoding="utf8"))
            result = []
            with zipfile.ZipFile(extended_path(draft)) as package:
                result.append(package.read("word/document.xml"))
                self.assertIn(b"TRACEVOLT 17.8 V", result[-1])
                relation_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
                comments = ET.fromstring(package.read("word/comments.xml"))
                by_id = {link.get(relation_ns + "id"): link.get(W + "anchor") for link in comments.iter(W + "hyperlink")}
                targets = [(rel.attrib["Target"], by_id.get(rel.get("Id")))
                           for rel in ET.fromstring(package.read("word/_rels/comments.xml.rels"))
                           if rel.get("TargetMode") == "External" and "源文件快照" in unquote(rel.get("Target", ""))]
            self.assertTrue(targets, draft)
            for link, attribute_anchor in targets:
                location, _, anchor = link.partition("#")
                location, anchor = unquote(location).replace("\\", "/"), unquote(anchor)
                anchor = attribute_anchor or anchor
                self.assertTrue(anchor, link)
                self.assertFalse(os.path.isabs(location))
                snap = Path(draft).parent / location
                self.assertTrue(extended_path(snap).is_file(), snap)
                if anchor:
                    with zipfile.ZipFile(extended_path(snap)) as snapshot:
                        doc = ET.fromstring(snapshot.read("word/document.xml"))
                        self.assertIn(anchor, [b.get(W + "name") for b in doc.iter(W + "bookmarkStart")])
            self.invoke("final", job.dir, "--template-comments", "keep", "--reviewer-comments", "keep")
            final, = extended_path(job.p("终稿")).glob("*.docx")
            with zipfile.ZipFile(final) as package:
                result.append(package.read("word/document.xml"))
            result.append(job.fingerprint(files_only=True))
            if baseline is None:
                baseline = result
            else:
                self.assertEqual(result, baseline)
            if depth == 8:
                manifest = extended_path(work / "来件[清单].json")
                row = {"target": str(target), "sources": [str(material)], "task": "按批注摘录项目背景"}
                manifest.write_text(json.dumps([row, row], ensure_ascii=False), encoding="utf-8")
                batch = json.loads(self.invoke("batch", "new", work / manifest.name, "--out", work / "批量交付", "--json"))
                batch_log = self.invoke("batch", "draft", batch["batch"], "--jobs", 2)
                self.assertTrue(all(len(Job(directory).drafts()) == 1 for directory in batch["jobs"]), batch_log[:500])
                actual, = extended_path(work / "批量交付").glob("批量交付清单_*.md")
                index = work / "批量交付" / actual.name
                self.assertEqual(index.parent, work / "批量交付")
                text = extended_path(index).read_text(encoding="utf-8")
                links = re.findall(r"(?m)^- (?:模板|草稿|审核报告|来源快照) .*?\]\(([^)]+)\)$", text)
                self.assertEqual(len(links), 8)
                self.assertTrue(all(extended_path(index.parent / unquote(url)).exists() for url in links))
