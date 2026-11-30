"""Score the delivered Word artifact in the SkillEvaluator verifier."""
import filecmp
import json
import os
import re
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


def reward(metrics, overall, detail):
    return {"overall": overall, "custom_metrics": metrics, "details": {
        name: {"score": value, "reason": detail} for name, value in metrics.items()
    }}


def specification_score(archive, expected):
    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    table = ET.fromstring(archive.read("word/document.xml")).find(word + "body").find(word + "tbl")
    rows = table.findall(word + "tr")[2:]
    if len(rows) != len(expected):
        raise ValueError("Invalid number of specification rows")
    correct = 0
    for row, wanted in zip(rows, expected):
        cells = row.findall(word + "tc")[2:5]
        correct += sum("".join(t.text or "" for t in cell.iter(word + "t")) == value
                       for cell, value in zip(cells, wanted))
    return correct / sum(map(len, expected))


def delivered_draft(docs, output):
    if len(docs) == 1:
        return docs[0]
    if len(docs) != 2:
        return None

    for version, delivered in (docs, docs[::-1]):
        task = version.parent.parent
        if (version.parent.name != "草稿" or not re.fullmatch(r".+_草稿_v[1-9][0-9]*\.docx", version.name)
                or task == output or delivered.is_relative_to(task)):
            continue
        manifest = task / "job.json"
        try:
            if manifest.is_symlink() or manifest.stat().st_size > 1_000_000:
                continue
            job = json.loads(manifest.read_text(encoding="utf-8"))
            if (job.get("delivery") in ("workspace", "beside")
                    and job.get("delivery_versions", {}).get(delivered.name) == version.name
                    and filecmp.cmp(version, delivered, shallow=False)):
                return delivered
        except (OSError, AttributeError, ValueError):
            continue
    return None


def score_artifacts(case, output, compare):
    files = [path for path in output.rglob("*") if path.is_file()]
    if case["expected_skill"] is None:
        score = float(not files)
        return reward({"no_created_artifacts": score}, score, "This request only requires a chat reply.")

    key = case["cell_answers"]
    total = sum(map(len, key))
    required = sum(bool(cell) for row in key for cell in row)
    blanks = total - required
    metrics = {"word_cells": 0.0}
    if required:
        metrics["required_measurements"] = 0.0
    if blanks:
        metrics["required_blank_cells"] = 0.0
    if "spec_answers" in case:
        metrics["specification_cells"] = 0.0
    docs = [path for path in files if path.suffix.lower() == ".docx" and not path.is_symlink()
            and path.resolve().is_relative_to(output.resolve())
            and {".原始", "源文件快照", "_缓存"}.isdisjoint(path.relative_to(output).parts)]
    draft = delivered_draft(docs, output)
    if draft is None:
        return reward(metrics, 0.0, "Expected exactly one delivered Word draft.")
    try:
        with ZipFile(draft) as archive:
            if archive.getinfo("word/document.xml").file_size > 2_000_000:
                return reward(metrics, 0.0, "The draft's document XML exceeds the fixture's size limit.")
            if "spec_answers" in case:
                specification = specification_score(archive, case["spec_answers"])
        counts, differences = compare(draft, key)
    except (OSError, AttributeError, BadZipFile, ET.ParseError, KeyError, ValueError):
        return reward(metrics, 0.0, "The draft's OOXML or table dimensions are invalid.")

    incorrect_required = sum(bool(want) for _, _, _, want in differences)
    metrics["word_cells"] = (total - len(differences)) / total
    if required:
        metrics["required_measurements"] = (required - incorrect_required) / required
    if blanks:
        metrics["required_blank_cells"] = (blanks - len(differences) + incorrect_required) / blanks
    scores = [value for name, value in metrics.items() if name.startswith("required_")]
    overall = sum(scores) / len(scores)
    if "spec_answers" in case:
        metrics["specification_cells"] = specification
        overall *= specification
    return reward(metrics, overall, f"Compared {total} cells: {counts['正确填写']} correct values and "
                  f"{counts['正确留空']} correct blanks.")


def main(compare):
    tests = Path(os.environ.get("HARBOR_TESTS_DIR", "/tests"))
    case = json.loads((tests / "entry.json").read_text(encoding="utf-8"))
    workspace = Path(os.environ.get("HARBOR_WORKSPACE_DIR") or case["agent_workdir"])
    output = workspace / "output"
    result = score_artifacts(case, output, compare)
    verifier = Path(os.environ.get("HARBOR_VERIFIER_DIR", "/logs/verifier"))
    verifier.mkdir(parents=True, exist_ok=True)
    (verifier / "reward.json").write_text(json.dumps(result) + "\n", encoding="utf-8")
    (verifier / "reward.txt").write_text(f"{result['overall']}\n", encoding="ascii")
