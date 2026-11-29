"""Score the delivered Word artifact in the SkillEvaluator verifier."""
import json
import os
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


def reward(metrics, overall, detail):
    return {"overall": overall, "custom_metrics": metrics, "details": {
        name: {"score": value, "reason": detail} for name, value in metrics.items()
    }}


def score_artifacts(case, output, compare):
    files = [path for path in output.rglob("*") if path.is_file()]
    if case["expected_skill"] is None:
        score = float(not files)
        return reward({"no_created_artifacts": score}, score, "This request only requires a chat reply.")

    metrics = {"word_cells": 0.0, "required_measurements": 0.0, "required_blank_cells": 0.0}
    docs = [path for path in files if path.suffix.lower() == ".docx" and not path.is_symlink()
            and path.resolve().is_relative_to(output.resolve())
            and {".原始", "源文件快照", "_缓存"}.isdisjoint(path.relative_to(output).parts)]
    if len(docs) != 1:
        return reward(metrics, 0.0, "Expected exactly one delivered Word draft.")
    key = case["cell_answers"]
    try:
        with ZipFile(docs[0]) as archive:
            if archive.getinfo("word/document.xml").file_size > 2_000_000:
                return reward(metrics, 0.0, "The draft's document XML exceeds the fixture's size limit.")
        counts, differences = compare(docs[0], key)
    except (OSError, AttributeError, BadZipFile, ET.ParseError, KeyError, ValueError):
        return reward(metrics, 0.0, "The draft's OOXML or table dimensions are invalid.")

    total = sum(map(len, key))
    required = sum(bool(cell) for row in key for cell in row)
    blanks = total - required
    incorrect_required = sum(bool(want) for _, _, _, want in differences)
    metrics = {
        "word_cells": (total - len(differences)) / total,
        "required_measurements": (required - incorrect_required) / required,
        "required_blank_cells": (blanks - len(differences) + incorrect_required) / blanks,
    }
    overall = (metrics["required_measurements"] + metrics["required_blank_cells"]) / 2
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
