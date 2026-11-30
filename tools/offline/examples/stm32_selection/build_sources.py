"""Build source-summary cells (column C5) from the registered comment ops,
then merge everything into ops_all.json for `add-op --replace`."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ops = json.loads((ROOT / "ops.json").read_text(encoding="utf-8"))
narrative = json.loads((ROOT / "narrative.json").read_text(encoding="utf-8"))

# --- T0: one source-summary cell per parameter row -------------------------
by_row = {}
for op in ops:
    if op.get("op") != "comment" or not op["anchor"].startswith("T0.R"):
        continue
    row = int(op["anchor"].split(".")[1][1:])
    text = op["text"]
    alias, _, rest = text.partition("】")
    by_row.setdefault(row, []).append((alias.lstrip("【"), rest.strip()))

source_ops = []
for row in sorted(by_row):
    if row == 17:
        value = "价格、库存、交期、实测功耗、EMC、软件兼容性不在三份数据手册中；须由采购、硬件和软件负责人补充证据，不作为器件事实填值。"
    else:
        value = "；".join(f"{alias} {rest}" for alias, rest in by_row[row])
    source_ops.append({"op": "set_text", "cell": f"T0.R{row}.C5", "text": value})

# --- T1: scoring rule per dimension ----------------------------------------
for op in ops:
    if op.get("op") == "comment" and op["anchor"].endswith(".C2") and op["anchor"].startswith("T1.R"):
        row = int(op["anchor"].split(".")[1][1:])
        rule = op["text"].replace("【评分口径】", "", 1)
        source_ops.append({"op": "set_text", "cell": f"T1.R{row}.C5", "text": rule})

merged = ops + source_ops + narrative
(ROOT / "ops_all.json").write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
print("parameter+score ops:", len(ops), "| source cells:", len(source_ops),
      "| narrative:", len(narrative), "| total:", len(merged))
print("sample T0.R1.C5:", source_ops[0]["text"])
