"""Suggested answers taken from the user's own request.

Every suggestion names the sentence of the request that supports it. A question without such a
sentence is listed in ``needs_user`` and still has to be asked. Suggestions never register anything:
the agent shows them, and registers them with ``answer`` only when the request already settles them.
"""
import csv
import io
import os
import re

from .common import DIError, decode_text
from .decisions import source_confirmation, needs_reviewer_reply, protected_question
from . import fs

SAMPLE_BY_ID = r"按样品(?:编号|号)|样品(?:编号|号)(?:一一)?对应|忽略模板(?:中|里)?没有的样品|而非列(?:的)?顺序|不按列(?:的)?顺序"
SEGMENTS = (r"段序|分段|段的?归属", r"留空|不填|省略|跳过")
DIMENSION = (r"量纲冲突|量纲不符|单位冲突|单位不一致|单位不符", r"留空|不填|跳过")
CONDITION_GAP = (r"工况不符|工况不一致|条件不符|条件不一致", r"留空|不填|跳过")
UNKNOWN_LABEL = (r"未知(?:的)?别名|无法识别的(?:标签|别名|测试项)|别名不明", r"留空|不填|跳过")
NO_EVIDENCE = (r"(?:尚无|没有|缺少|无)(?:相应|对应)?(?:证据|依据)", r"留空|跳过|不填")
BLANK_LABEL = r"留空|跳过|不填|省略|不纳入"
MANIFEST = r"程序清单|测试清单|测试程序"
MANIFEST_FILE = r"([^\s，,。；;：:“”\"'（）()]+\.(?:csv|xlsx))"
EVIDENCE_KEYS = ("td:map:", "td:alias:", "td:units:", "td:conditions:", "td:no_suffix")


def sentences(task):
    return [s.strip() for s in re.split(r"[。！？!?；;\n]+", task or "") if s.strip()]


def _find(sents, rule):
    topic, action = rule
    return next((s for s in sents if re.search(topic, s) and re.search(action, s)), None)


def _option(q, test):
    return next((i for i, o in enumerate(q.get("options", [])) if test(o)), None)


def manifest_file(job, sents):
    """The test program list named in the request, its labels and whether a list is already registered."""
    sentence = next((s for s in sents if re.search(MANIFEST, s)), None)
    if not sentence:
        return None
    names = re.findall(MANIFEST_FILE, sentence)
    roots = [os.getcwd(), os.path.dirname(job.data["target"]["path"])]
    roots += [os.path.dirname(src["path"]) for src in job.data.get("sources", [])]
    path = next((os.path.abspath(name if os.path.isabs(name) else os.path.join(root, name))
                 for name in names for root in roots
                 if fs.is_file(name if os.path.isabs(name) else os.path.join(root, name))), None)
    labels = None
    if path and path.lower().endswith(".csv"):
        try:
            with fs.open(path, "rb") as stream:
                text = decode_text(stream.read(), strict=True).text
            labels = {(row.get("标签") or "").strip().casefold()
                      for row in csv.DictReader(io.StringIO(text, newline=""))}
        except (OSError, UnicodeError, DIError, csv.Error):
            labels = None
    registered = bool((job.read("answers.json", {}) or {}).get("_program_manifest"))
    return {"sentence": sentence, "path": path, "name": names[0] if names else None,
            "registered": registered, "labels": labels}


def suggest_one(job, q, sents, manifest):
    """Return (option index, supporting sentence, kind); kind is task, evidence or None."""
    key, task = q["key"], job.data.get("task", "")
    if key.startswith(("src:verify:", "src:spec:")):
        flag = "ok" if key.startswith("src:verify:") else "applicable"
        idx = _option(q, lambda o: o["effect"].get(flag) is True)
        for s in sents if idx is not None else ():
            if source_confirmation(key, s, explicit=True):
                return idx, s, "task"
    elif key.startswith("td:samplemap"):
        s, idx = next((s for s in sents if re.search(SAMPLE_BY_ID, s)), None), _option(q, lambda o: "samplemap" in o["effect"])
        if s and idx is not None:
            return idx, s, "task"
    elif key.startswith("td:review"):
        text = q.get("question", "")
        rule = (DIMENSION if re.search("单位", text) and re.search("不一致|冲突|不符", text)
                else CONDITION_GAP if re.search("工况|条件", text) else None)
        s, idx = rule and _find(sents, rule), _option(q, lambda o: o["effect"].get("ok") is True)
        if s and idx is not None:
            return idx, s, "task"
    if key.startswith(EVIDENCE_KEYS) and manifest and not manifest["registered"]:
        labels = manifest.get("labels")
        if labels is None or not q.get("source_labels") or any(x.casefold() in labels for x in q["source_labels"]):
            return None, manifest["sentence"], "evidence"
    if key.startswith("td:map:"):
        blank = _option(q, lambda o: "map" in o["effect"] and o["effect"]["map"] is None)
        rule = SEGMENTS if q.get("requires_program") else UNKNOWN_LABEL if "无法识别" in q.get("question", "") else None
        s = rule and _find(sents, rule)
        if s and blank is not None and not needs_reviewer_reply(key, q["options"][blank]["effect"], task, s,
                                                                 requires_program=q.get("requires_program", False)):
            return blank, s, "task"
    if key.startswith(("td:units:", "td:conditions:", "td:no_suffix")):
        for idx, option in enumerate(q["options"]):
            effect = option["effect"]
            if effect.get("units") or effect.get("conditions") or effect.get("no_suffix") == "keep":
                s = next((s for s in sents if not needs_reviewer_reply(key, effect, task, s)), None)
                if s:
                    return idx, s, "task"
    if key.startswith(("td:", "src:")):
        s, idx = _find(sents, NO_EVIDENCE), _option(q, lambda o: re.search(BLANK_LABEL, o["label"]))
        if s and idx is not None and not needs_reviewer_reply(key, q["options"][idx]["effect"], task, s,
                                                               requires_program=q.get("requires_program", False)):
            return idx, s, "task"
    return None, None, None


def _assemble(prefix, picks, quotes, evidence_path, extra):
    args = None
    if picks or evidence_path:
        args = list(prefix) + ["%s=%d" % (pick["id"], pick["choice"]) for pick in picks]
        if quotes:
            args += ["--user-quote", "。".join(quotes) + "。"]
        if evidence_path:
            args += ["--evidence", evidence_path]
        args += ["--draft", "--json"]
    return dict(extra, suggested_args=args)


def summary(answers, needs_user, evidence_note):
    parts = []
    picks = [a["id"] for a in answers if "choice" in a]
    if picks:
        parts.append("%s 可按委托原话登记（依据见 suggested_answers，命令见 suggested_args）" % "、".join(picks))
    if evidence_note:
        parts.append(evidence_note)
    if needs_user:
        parts.append("%s 在委托中没有依据，需请用户选择" % "、".join(n["id"] for n in needs_user))
    return "；".join(parts) + "。" if parts else ""


def suggest(job, questions):
    """Suggestions for the pending questions of one job."""
    task = job.data.get("task", "")
    sents = sentences(task)
    manifest = manifest_file(job, sents)
    answers, needs_user, quotes, evidence = [], [], [], None
    for q in questions:
        idx, basis, kind = suggest_one(job, q, sents, manifest)
        if kind == "evidence":
            evidence = manifest
            answers.append({"id": q["id"], "evidence": manifest["path"] or manifest["name"], "basis": basis})
        elif idx is not None:
            answers.append({"id": q["id"], "choice": idx + 1, "label": q["options"][idx]["label"], "basis": basis})
        else:
            rec = q.get("recommended", 0)
            needs_user.append({"id": q["id"], "topic": q["topic"], "recommended": rec + 1,
                               "label": q["options"][rec]["label"] if q.get("options") else ""})
            continue
        if basis not in quotes:
            quotes.append(basis)
    byid = {q["id"]: q for q in questions}
    picks = [a for a in answers if "choice" in a]
    quote = "。".join(quotes) + "。" if quotes else None
    multiple = sum(protected_question(byid[a["id"]]["key"]) for a in picks) > 1
    for pick in list(picks):
        q = byid[pick["id"]]
        if needs_reviewer_reply(q["key"], q["options"][pick["choice"] - 1]["effect"], task, quote,
                                requires_program=q.get("requires_program", False), refs=(q["id"],),
                                choice=pick["choice"], multiple=multiple):
            picks.remove(pick)
            answers.remove(pick)
            needs_user.append({"id": q["id"], "topic": q["topic"], "recommended": pick["choice"], "label": pick["label"]})
    evidence_path = evidence and (evidence["path"] or evidence["name"])
    note = ("委托提到测试程序清单 %s，登记后可解决 %s" % (evidence_path, "、".join(a["id"] for a in answers if "evidence" in a))
            if evidence else "")
    return _assemble(["answer", job.dir], picks, quotes, evidence_path,
                     {"suggested_answers": answers, "needs_user": needs_user,
                      "message": summary(answers, needs_user, note)})


def suggest_batch(batch_path, items, pairs):
    """Batch suggestions: only when every job sharing a question gets the same suggestion."""
    jobs = {job.dir: (job, {q["id"]: q for q in qs}) for job, qs in pairs}
    context = {}
    answers, needs_user, quotes, evidence_paths = [], [], [], set()
    for item in items:
        seen = set()
        basis = None
        for jd, qid in item["jobs"]:
            job, byid = jobs.get(jd, (None, {}))
            q = byid.get(qid)
            if job is None or q is None:
                seen.add(None)
                continue
            if jd not in context:
                sents = sentences(job.data.get("task", ""))
                context[jd] = (sents, manifest_file(job, sents))
            sents, manifest = context[jd]
            idx, basis, kind = suggest_one(job, q, sents, manifest)
            seen.add((idx, kind))
            if kind == "evidence":
                evidence_paths.add(manifest["path"] or manifest["name"])
        single = next(iter(seen)) if len(seen) == 1 else None
        if single and single[1] == "task":
            answers.append({"id": item["id"], "choice": single[0] + 1, "label": item["options"][single[0]], "basis": basis})
        elif single and single[1] == "evidence":
            answers.append({"id": item["id"], "evidence": sorted(evidence_paths)[0] if evidence_paths else None, "basis": basis})
        else:
            rec = item.get("recommended", 0)
            needs_user.append({"id": item["id"], "topic": item["topic"], "recommended": rec + 1,
                               "label": item["options"][rec] if item["options"] else ""})
            continue
        if basis not in quotes:
            quotes.append(basis)
    evidence_path = next(iter(evidence_paths)) if len(evidence_paths) == 1 else None
    note = "委托提到测试程序清单，登记后可解决部分问题" if evidence_paths else ""
    if len(evidence_paths) > 1:
        note += "（各任务的清单不同，请用 --evidence 指向 J1、J2 到清单路径的 JSON 目录）"
    picks = [a for a in answers if "choice" in a]
    return _assemble(["batch", "answer", str(batch_path)], picks, quotes, evidence_path,
                     {"suggested_answers": answers, "needs_user": needs_user,
                      "message": summary(answers, needs_user, note)})
