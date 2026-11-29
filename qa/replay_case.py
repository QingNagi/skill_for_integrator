"""Replay blind cases with a fixed operator policy and compare submissions, rejections and scores.

The policy follows the skill instructions without a model: pass the request verbatim, attach the
program list that the request names, register what the request settles and take the recommended
option where it gives no basis. When a submission is turned back, it repeats the choices with a
numbered reply, as the agents did in the 1.3.0 review. Two skill trees can be compared on the same
sealed cases, for example the previous release and the working copy.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from blind_variants import metrics, read_key  # noqa: E402


def call(di, args, cwd, env):
    proc = subprocess.run([sys.executable, "-B", str(di)] + [str(x) for x in args], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = proc.stdout.strip().splitlines()
    try:
        return json.loads(lines[-1])
    except (ValueError, IndexError):
        raise RuntimeError("%s 没有返回 JSON：%s %s" % (args[0], proc.stdout[-1500:], proc.stderr[-1500:]))


def policy_choice(q):
    """1-based option for a question the request does not settle explicitly."""
    effects = [o["effect"] for o in q["options"]]
    if q["key"].startswith(("src:verify:", "src:spec:", "td:review")):
        for i, e in enumerate(effects):
            if e.get("ok") is True or e.get("applicable") is True:
                return i + 1
    return q.get("recommended", 0) + 1


def replay(tree, case, key_path, work, operator_quote):
    di = Path(tree) / "traced-template-fill/scripts/di.py"
    folder = Path(work) / case.name
    shutil.copytree(case, folder)
    env = dict(os.environ, PYTHONUTF8="1", DI_USER_DATA_DIR=str(Path(work) / ("user-data-" + case.name)))
    task = (folder / "委托.md").read_text("utf-8")
    manifest = folder / "本批测试程序清单.csv"
    help_text = subprocess.run([sys.executable, str(di), "run", "--help"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace").stdout
    first = ["run", "--draft", "--json", "-t", "模板.docx", "-s", "详细规范.docx", "-s", "测量表.xlsx", "--task", task]
    supports_evidence = "--evidence" in help_text
    if supports_evidence:
        first += ["--evidence", manifest.name]
    log = {"tree": str(tree), "case": case.name, "run_evidence": supports_evidence, "rounds": []}
    result = call(di, first, folder, env)
    submissions, rejections = 1, 0   # The first run counts as a submission, as in the 1.3.0 review.
    evidence_sent = supports_evidence
    while result.get("status") == "needs_answers" and submissions < 6:
        job = Path(result["job"])
        questions = {q["id"]: q for q in json.loads((job / "questions.json").read_text("utf-8")) if not q.get("answered")}
        round_log = {"asked": sorted(questions, key=lambda x: int(x[1:])), "groups": result.get("question_groups", {}),
                     "suggested": [a["id"] + ("=%d" % a["choice"] if "choice" in a else "←清单") for a in result.get("suggested_answers", [])],
                     "needs_user": [n["id"] for n in result.get("needs_user", [])]}
        args = list(result.get("suggested_args") or [])
        if args:
            picks = [n["id"] + "=" + str(n["recommended"]) for n in result.get("needs_user", [])]
            cut = args.index("--user-quote") if "--user-quote" in args else args.index("--draft")
            args[cut:cut] = picks
            round_log["source"] = "suggested_args"
        else:
            # Labels declared in the program list are settled by --evidence; the others take the policy choice.
            declared = set()
            if manifest.is_file():
                import csv
                with manifest.open(encoding="utf-8-sig", newline="") as stream:
                    declared = {(row.get("标签") or "").strip().casefold() for row in csv.DictReader(stream)}
            picks = ["%s=%d" % (qid, policy_choice(q)) for qid, q in sorted(questions.items(), key=lambda x: int(x[0][1:]))
                     if not (q["key"].startswith("td:map:") and any(x.casefold() in declared for x in q.get("source_labels", [])))]
            args = ["answer", str(job)] + picks + ["--user-quote", operator_quote, "--draft", "--json"]
            if not evidence_sent and any(q["key"].startswith("td:map:") for q in questions.values()):
                args += ["--evidence", manifest.name]
                evidence_sent = True
            round_log["source"] = "policy"
        round_log["submitted"] = [a for a in args if re.fullmatch(r"[QB]\d+=\d+", a)]
        result = call(di, args, folder, env)
        submissions += 1
        turned_back = bool(result.get("rejected")) or "未登记" in str(result.get("reason", ""))
        round_log["rejected"] = [r["id"] for r in result.get("rejected", [])] or (["all"] if turned_back else [])
        round_log["reason"] = result.get("reason")
        log["rounds"].append(round_log)
        if turned_back:
            rejections += 1
            if not result.get("rejected"):
                # 1.3.0 returns the whole submission; repeat it with a numbered reply.
                numbered = " ".join(round_log["submitted"])
                retry = list(args)
                retry[retry.index("--user-quote") + 1] = numbered
                result = call(di, retry, folder, env)
                submissions += 1
                log["rounds"].append({"source": "numbered_retry", "submitted": round_log["submitted"],
                                      "rejected": [r["id"] for r in result.get("rejected", [])]})
    log.update(submissions=submissions, rejections=rejections, status=result.get("status"),
               next_action=result.get("next_action"), task_complete=result.get("task_complete"))
    if result.get("status") == "draft_ready":
        key = read_key(Path(key_path), Path(key_path).with_suffix(".sha256"))
        score = metrics(key, Path(result["draft"]))
        score.pop("differences", None)
        log["score"] = score
        log["excerpts"] = [e.get("source_text", e.get("error", "")) for e in result.get("review_excerpts", [])][:2]
        log["message"] = result.get("message")
    return log


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path, help="blind_variants generate 生成的公开题目录")
    parser.add_argument("vault", type=Path, help="对应的封存答案目录")
    parser.add_argument("--tree", type=Path, action="append", required=True, help="要比较的仓库目录，可多次给出")
    parser.add_argument("--out", type=Path, help="把结果写成 JSON")
    parser.add_argument("--quote", default="合成审核人口述：已核对型号、批号、样品号和本批详细规范的适用性。仅采用中间电压（标称）数据。"
                                           "按样品编号而非列顺序填写，忽略模板没有的样品。未知别名、缺少段序、工况不符、量纲冲突的实测值留空。",
                        help="旧版本无建议答案时使用的委托原话")
    args = parser.parse_args()
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for t, tree in enumerate(args.tree):
            for case in sorted(p for p in args.public.glob("case-*") if p.is_dir()):
                work = Path(tmp) / ("tree%d" % t)
                work.mkdir(exist_ok=True)
                results.append(replay(tree.resolve(), case, args.vault / (case.name + ".json"), work, args.quote))
    text = json.dumps(results, ensure_ascii=False, indent=1)
    if args.out:
        args.out.write_text(text, "utf-8")
    print(text)
    return int(any(r.get("status") != "draft_ready" or r.get("score", {}).get("wrong_fills") for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
