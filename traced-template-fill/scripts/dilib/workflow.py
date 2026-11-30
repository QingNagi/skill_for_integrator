"""Machine-readable workflow results and opt-in phase timing."""
import json
import os
import sys
import time
from collections import Counter
from contextlib import contextmanager

from .common import short


@contextmanager
def timed(phase):
    if os.environ.get("DI_TIMING") != "1":
        yield
        return
    start = time.perf_counter()
    try:
        yield
    finally:
        print(json.dumps({"phase": phase, "seconds": round(time.perf_counter() - start, 6)}),
              file=sys.stderr, flush=True)


def ask_form(questions, *, full=False):
    form = []
    for q in questions:
        rec = q.get("recommended", 0)
        options = sorted(enumerate(q["options"]), key=lambda item: item[0] != rec)
        if not full:
            options = options[:4]
        choices = [{"label": (o["label"] if full else short(o["label"], 40)) + ("（推荐）" if i == rec else ""),
                    "description": "选项%d" % (i + 1)} for i, o in options]
        if len(choices) < 2:
            choices.append({"label": "其他（我来说明）", "description": "直接提供说明文字"})
        prompt = "%s %s" % (q["id"], q["question"])
        form.append({"question": prompt if full else prompt[:400], "header": q["topic"][:12],
                     "multiSelect": bool(q.get("multi")), "options": choices})
    return form


def review_references(report):
    refs = []
    entries = [*report.get("fills", []), *report.get("held_measurements", [])]
    def priority(row):
        check = row.get("check", "")
        return 0 if "按常用修约" in check else 1 if "超出限值" in check else 2
    for row in sorted(entries, key=priority):
        source = row.get("source", "")
        if row.get("check") and "!" in source:
            alias, _, locations = source.partition(":")
            refs.extend(alias + ":" + loc.strip() for loc in locations.split(";") if "!" in loc)
    for item in report.get("stale", []):
        if item.get("cell"):
            refs.append("T:" + item["cell"])
    return list(dict.fromkeys(refs))[:5]


def planned_text(operations):
    """Final plain text requested for each explicitly written block or cell, in operation order."""
    values = {}
    for op in operations:
        if op["op"] == "set_cell" and op.get("cell"):
            values[op["cell"]] = "".join(run[0] for run in op.get("runs", []))
        elif op["op"] == "set_text" and (op.get("cell") or op.get("block")):
            values[op.get("cell") or op["block"]] = op["text"]
    return values


def review_summary(report, unresolved):
    """Explain flagged measurements and account separately for retained template values."""
    filled = {row["target"] for row in report.get("fills", []) if "source_sample" in row and row.get("value")}
    held = report.get("held_measurements", [])
    targets = report.get("measurement_targets")
    reasons = Counter(item.get("detail") or item.get("name") or item.get("kind") or "待核"
                      for item in unresolved if not item.get("spec_question"))
    holds = Counter(row.get("check") or row.get("how") or "来源未确认" for row in held)
    coverage = "registered_only"
    retained = 0
    if targets is None:
        # Old plans only recorded cells explicitly held by a matching source.
        filled_count, blank_count = len(filled), len(held)
    else:
        coverage = "mapped_template_cells"
        writes = report.get("measurement_written", {})
        blanks = {cid for cid, original in targets.items() if not writes.get(cid, original).strip()}
        classified = {row["target"] for row in held}
        if blanks - classified:
            holds["没有可写入的对应实测值"] += len(blanks - classified)
        filled_count = sum(bool(value.strip()) for value in writes.values())
        blank_count = len(blanks)
        retained = len(targets.keys() - writes.keys() - blanks)
    return {"measurement_fills": filled_count, "measurement_holds": blank_count,
            "measurement_retained": retained, "coverage": coverage,
            "unverified_reasons": [{"reason": s, "count": n} for s, n in reasons.items()],
            "hold_reasons": [{"reason": s, "count": n} for s, n in holds.items()]}


def review_entries(report):
    """Filled or held measurements whose source cell needs a human look."""
    rows = [*(report or {}).get("fills", []), *(report or {}).get("held_measurements", [])]
    return [row for row in rows if row.get("check") and "!" in row.get("source", "")]


def review_excerpts(job, references, report=None):
    """Read the selected original cells from the same source models used for this draft.
    Sheet cells come with their header row and row labels (parameter, unit, condition)."""
    from .common import DIError
    from .content import parse_ref, render_block, render_cell_context, render_sheet

    context = {}
    for row in review_entries(report):
        for part in row["source"].split(";"):
            context.setdefault(part.strip(), row)
    excerpts = []
    for reference in references:
        alias, address = parse_ref(reference)
        model = job.model(alias)
        try:
            if model.m["type"] == "xlsx":
                row = context.get(reference, {})
                try:
                    value = render_cell_context(model, address, row.get("header_row"), row.get("label_col"))
                except (DIError, ValueError, IndexError, KeyError, TypeError):
                    value = render_sheet(model, address, cell_chars=None)
            else:
                value = render_block(model, address, full=True)
        except (DIError, ValueError, IndexError) as exc:
            excerpts.append({"ref": reference, "error": str(exc)})
        else:
            excerpts.append({"ref": reference, "source_text": value})
    return excerpts


def review_items(job, report, limit=12):
    """One self-contained line of facts per place the recipient should check."""
    import re
    from .content import parse_ref, sheet_cell_context
    items = []
    for row in review_entries(report):
        ref = row["source"].split(";")[0].strip()
        item = {"target": row.get("target", ""), "parameter": row.get("symbol", ""),
                "sample": str(row.get("target_sample") or row.get("source_sample") or ""), "source": ref,
                "source_value": str(row.get("raw", "")), "written": row.get("value", ""), "reason": row["check"]}
        try:
            alias, address = parse_ref(ref)
            model = job.model(alias)
            if model.m["type"] == "xlsx":
                cells = sheet_cell_context(model, address, row.get("header_row"), row.get("label_col"))["cells"]
                labels = cells[0]["row"] if cells else {}
                item["row_labels"] = labels
                for name, value in labels.items():
                    if "单位" in name:
                        item["unit"] = value
                    elif re.search("条件|工况", name):
                        item["condition"] = value
        except Exception:  # The excerpt is advisory; the report keeps the authoritative record.
            pass
        items.append(item)
    for stale in (report or {}).get("stale", []):
        items.append({"target": stale.get("cell", ""), "parameter": stale.get("param", ""), "sample": stale.get("sample", ""),
                      "source": "", "source_value": "", "written": stale.get("text", ""), "kind": "stale",
                      "reason": stale.get("why") or "模板原有值，本批未核"})
    return items[:limit]


def describe_item(item):
    where = item["source"].split(":", 1)[-1] if item.get("source") else ""
    extra = "，".join(x for x in (item.get("unit"), item.get("condition")) if x)
    origin = "源表 %s 为 %s%s，" % (where, item.get("source_value", ""), "（%s）" % extra if extra else "") if where else ""
    if item.get("kind") == "stale":
        action = "保留模板原值“%s”" % short(item.get("written", ""), 20)
    else:
        action = "已填 %s" % item["written"] if item.get("written") else "已留空"
    head = " ".join(x for x in (item.get("parameter"), "样品%s" % item["sample"] if item.get("sample") else "") if x)
    return "%s：%s%s；%s（目标格 %s）" % (head or item.get("target", ""), origin, item.get("reason", ""), action, item.get("target", ""))


def delivery_message(result, version=None):
    """Text the agent can pass on as is: where the files are, what was filled and what to check."""
    summary = result.get("review_summary", {})
    draft = result.get("delivered_draft") or result["draft"]
    snapshots = result.get("delivered_snapshots") or result["snapshots"]
    lines = ["草稿%s已生成：%s" % (" v%d " % version if version else "", draft),
             "审核报告：%s" % result["report"],
             "来源快照：%s（批注里的原文链接指向这里，请与草稿一起保留）" % snapshots]
    if draft != result["draft"]:
        lines.append("任务目录副本：%s" % result["draft"])
        lines.append("如直接在交付副本上改过内容，定稿时用 `final <任务目录> --draft \"%s\"` 指定该副本。" % draft)
    holds = "；".join("%s %d 格" % (h["reason"], h["count"]) for h in summary.get("hold_reasons", []))
    lines.append("实测已填 %d 格，留空 %d 格%s。" % (summary.get("measurement_fills", 0), summary.get("measurement_holds", 0),
                                                 "（%s）" % holds if holds else ""))
    items = result.get("review_items") or []
    if items:
        lines.append("请重点核对以下 %d 处：" % len(items))
        lines.extend("%d. %s" % (i, describe_item(item)) for i, item in enumerate(items, 1))
    lines.append("未填 %d 项，待核 %d 项，原有值未核 %d 项，未读取 %d 项，明细见审核报告。" % (
        result.get("unfilled", 0), result.get("unverified", 0), result.get("stale", 0), result.get("unread", 0)))
    lines.append("可直接在草稿中修改或加批注，保存后告诉我“按批注修改”或“确认定稿”。")
    return "\n".join(lines)


def plan_result(job, plan):
    remaining = [q for q in plan["questions"] if not q.get("answered")]
    ids = {q["key"]: q["id"] for q in remaining}
    groups = {}
    shown = []
    for q in remaining:
        parent = ids.get(q.get("conditional_on"))
        if parent:
            groups.setdefault(parent, []).append(q["id"])
        if q.get("preview"):
            # Name every check still open that the follow-up depends on, not only the last one.
            checks = [ids[key] for key in [q.get("conditional_on"), *(q.get("requires") or [])] if key in ids]
            checks = sorted(set(checks), key=lambda qid: int(qid[1:]))
            if checks:
                q = dict(q, question="（%s 确认后生效，可一并回答）%s" % ("、".join(checks), q["question"]))
        shown.append(q)
    result = {"status": "needs_answers" if remaining else "planned", "question_groups": groups, "job": job.dir,
              "next_action": "ask_user" if remaining else "draft",
              "pending": len(remaining), "questions": ask_form(shown[:4]), "all_questions": ask_form(shown, full=True),
              "details": job.p("questions.md")}
    result["path_warnings"] = getattr(job, "data", {}).get("path_warnings", [])
    again = [ids[key] for key in plan.get("reconfirm") or [] if key in ids]
    if again:
        result.update(reconfirm=again, reason="来源核对的选择在回答之后发生变化，%s 需要重新确认" % "、".join(again))
    if remaining and hasattr(job, "data"):
        from .suggestions import suggest
        result.update(suggest(job, remaining))
    return result
