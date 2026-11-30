"""Stage the source skill, synthetic fixtures, and private Harbor verifier."""
import argparse
import csv
import hashlib
import inspect
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "qa"))
from accuracy_suite import PARAMETERS, TASK, W, compare_cells, generate, rotated
sys.path.insert(0, str(ROOT / "tools"))
from build_offline_bundle import skill_bytes, source_files


def storage_path(path):
    path = path.absolute()
    if os.name != "nt" or str(path).startswith("\\\\?\\"):
        return path
    name = str(path)
    return Path("\\\\?\\UNC\\" + name[2:] if name.startswith("\\\\") else "\\\\?\\" + name)


def omit_measurements(book_path, symbol):
    book = load_workbook(book_path)
    sheet = book.active
    rows = [row[0].row for row in sheet.iter_rows(min_row=2) if row[0].value == f"{symbol}_Vnorm"]
    if len(rows) != 1:
        raise ValueError(f"Missing fixture row for {symbol}")
    # RIN's second measurement is on the following, unlabeled row.
    sheet.delete_rows(rows[0], 2 if symbol == "RIN" else 1)
    book.save(book_path)
    book.close()


def single_condition_book(path):
    book = load_workbook(path)
    sheet = book.active
    headers, *rows = sheet.values
    sheet.delete_rows(1, sheet.max_row)
    sheet.append([headers[0], "工况", "单位", *headers[1:]])
    units = {"VREF_Vnorm": "V", "FCLK_Vnorm": "MHz"}
    for label, *values in rows:
        if label in units:
            sheet.append([label, "中间电压", units[label], *values])
    book.save(path)
    book.close()


def stage_case(case, sealed, expected, acquisition, fixtures, skill_name):
    if case.get("expected_skill", skill_name) is None:
        return
    sample = case.pop("sample")
    case_id = case["id"]
    omitted = case.pop("omit", None)
    scenario = case.pop("scenario", None)
    depth = case.pop("depth", 0)
    folder = fixtures / case_id
    incoming = folder
    for number in range(depth):
        incoming /= f"{number:02d} " + "交付层𠀀 数据" * 6
    incoming.mkdir(parents=True)
    source = sealed / f"示例{sample}"
    for name in ("模板.docx", "详细规范.docx"):
        shutil.copyfile(source / name, incoming / name)
    book, = source.glob("*.xlsx")
    identity = book.stem.removesuffix(" 测量表")
    long_name = f"{identity} {'测量记录' * 19}测量_{book.suffix}"  # 254 UTF-8 bytes
    name = book.name.replace("L120", "L119") if scenario == "excluded_batch" else book.name
    book_path = incoming / (long_name if depth else name)
    shutil.copyfile(book, book_path)
    cells = expected[source.name]
    parameters = rotated(PARAMETERS, sample - 1)
    if omitted:
        omit_measurements(book_path, omitted)
        cells = [[""] * len(row) if parameter[1] == omitted else row for row, parameter in zip(cells, parameters)]
    if scenario == "single_condition":
        single_condition_book(book_path)
        cells = [row if parameter[1] in {"VREF", "FCLK"} else [""] * len(row) for row, parameter in zip(cells, parameters)]
    elif scenario == "excluded_batch":
        workbook = load_workbook(book_path)
        workbook.active.title = workbook.active.title.replace("L120", "L119")
        workbook.save(book_path)
        workbook.close()
        cells = [[""] * len(row) for row in cells]
    else:
        with (incoming / "本批采集说明.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(acquisition[0])
            writer.writerows(row for row in acquisition[1:] if row[0] == f"DEMO{4099 + sample}" and row[5] != omitted)
    case["files"] = [f"evals/files/{case_id}"]
    case["expected_skill"] = skill_name
    case["cell_answers"] = cells
    sample_labels = "、".join(f"{sample_id}#" for sample_id in rotated([1, 2, 3, 4, 5], sample - 1))
    reference_rows = "\n".join(
        f"{parameter[1]} = " + "、".join(value or "留空" for value in row)
        for parameter, row in zip(parameters, cells)
    )
    case["expected_output"] += f"\n封存的实测格对照。样品列按模板为 {sample_labels}。"
    case["prompt"] += f" 来件在当前任务工作区的 input/{case_id}/，其中有模板、详细规范、测量表"
    if scenario:
        case["spec_answers"] = [[lo, hi, unit] for _, _, lo, hi, unit, _ in parameters]
        case["prompt"] += "。"
    else:
        case["expected_output"] += "同一样品同一参数的重复测量含失败状态时，该格留空，即使另一次测量有数值。"
        case["prompt"] += (
            "与本批采集说明.csv。我已核对，详细规范适用于本批模板，实测记录属于本批。实测单位以本批采集说明为准。"
            f"{TASK}同一样品同一参数的重复测量混有失败状态时，实测值留空，即使同一组还有数值。"
            "缺少段序依据的实测值留空。缺少依据的实测值留空，继续生成草稿。"
        )
    case["expected_output"] += "\n" + reference_rows
    case["prompt"] += "保持原件完整。请把 Word 草稿和伴随文件放在当前任务工作区的 output/ 下，给出实际草稿路径。只要草稿。"


def prepare(destination):
    dataset = json.loads((HERE / "evals.json").read_text(encoding="utf-8"))
    if destination.name != dataset["skill_name"]:
        raise ValueError(f"Stage under a directory named {dataset['skill_name']}")
    destination = storage_path(destination)
    destination.mkdir(parents=True)
    for original, relative in source_files():
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(skill_bytes(original, relative))
        if os.name != "nt" and relative == "run.sh":
            path.chmod(0o755)
    evals = destination / "evals"
    evals.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        sealed = Path(tmp) / "accuracy"
        generate(sealed)
        key = (sealed / "expected.json").read_bytes()
        if hashlib.sha256(key).hexdigest() != (sealed / "expected.sha256").read_text(encoding="ascii").strip():
            raise ValueError("Accuracy fixture answer seal does not match")
        with (sealed / "本批采集说明.csv").open(encoding="utf-8-sig", newline="") as stream:
            acquisition = list(csv.reader(stream))
        expected = json.loads(key)
        for case in dataset["evals"]:
            stage_case(case, sealed, expected, acquisition, evals / "files", dataset["skill_name"])
    (evals / "evals.json").write_text(json.dumps(dataset, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    shutil.copyfile(HERE / "config.yml", evals / "config.yml")
    shutil.copytree(HERE / "environment", evals / "environment")
    # Harbor copies one standalone grader into /tests, so include the exact shared
    # QA comparison function there. The key only travels in verifier entry.json.
    grader = (HERE / "grader.py").read_text(encoding="utf-8")
    (evals / "grader.py").write_text(
        f"{grader}\n\nW = {W!r}\n\n{inspect.getsource(compare_cells)}"
        "\n\nif __name__ == '__main__':\n    main(compare_cells)\n",
        encoding="utf-8",
    )
    return dataset


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    cases = prepare(args.destination)["evals"]
    print(f"Staged {len(cases)} synthetic cases at {args.destination}")
