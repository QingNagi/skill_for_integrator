---
name: traced-template-fill
description: "Use when filling or reviewing an existing Word template from specs, spreadsheets or scans with source comments. 用于把规范、任务书、测试表或扫描件填进已有 Word 模板：填验证记录、批量填表、按批注摘抄规范、修改草稿和审核定稿。终稿可交付 DOCX 或导出 PDF/Markdown/XLSX。不用于新写文档或只做格式转换。"
compatibility: "Claude Code、Codex 及可执行本地命令的 Agent。源码需 Python 3.10+。离线运行时自带 Python、中英文 OCR 和 PDF 后端。旧格式转换及 PDF 导出使用本机 Office、WPS 或 LibreOffice。"
allowed-tools: ""
metadata:
  author: QingNagi
  version: "1.4.6"
  tags: "word, docx, template-filling, source-tracing, verification-records, ocr"
---

# 溯源填写助手

## Purpose · 用途

将用户提供的规范、任务书和实测数据填进已有 Word 模板。交付物是带逐项来源批注的草稿、来源快照与审核报告。用户确认后再定稿。

## 首次收到技能附件

用户把技能交给你在内网配置时，先查看附件内与本文件同级的内容。配置任务到环境验收为止。

- 完整离线套装在本文件旁放有运行时压缩包、SHA-256 校验清单、平台启动器和《内网使用手册》。Windows x64 用 ZIP，GNU/Linux 用与 `uname -m` 对应的 x86_64 或 aarch64 包。打开手册的“收到一个技能附件时”，按示例使用随包的 Python、PDF 后端和中英文 OCR 完成配置。
- 同级有 `scripts/di.py`、`run.cmd` 和 `run.sh` 时，可用完整源码目录和本机 Python 3.10+ 配置 DOCX/XLSX 与文本能力。只收到这张 `SKILL.md` 时，请交付方补给对应平台的完整包，或给已有 Python 的机器提供源码 ZIP。
- 将归档中的整个 `traced-template-fill/` 放入当前项目的技能发现目录，Claude Code 用 `.claude/skills/`，Codex 用 `.agents/skills/`。已有同名目录时保留原件，先核对是否已是当前包。没有技能发现机制的命令型 Agent 可使用用户指定的本地目录。
- 从项目工作目录调用安装位置的 `run.cmd doctor`（Windows）或 `sh "/安装位置/run.sh" doctor`（Linux）。报告技能路径、实际 Python 和可用功能。验收完整包时，检查 PDF 文本、渲染与中英文 OCR 均就绪。重新打开项目会话并在技能列表核实 `traced-template-fill`，当前会话无法核实时注明待验证。

## Prerequisites · 调用入口

用当前宿主已加载的本文件所在目录定位入口，保持用户的工作目录。Windows 的 CMD 或 PowerShell 调用同级 `run.cmd`，Git Bash 和 Linux 用 `bash run.sh` 并给出启动脚本的完整路径。以下统一写作 `DI`。已提供匹配运行时的电脑，首次业务调用自行部署，下次复用。输入可以是任意可读目录里的文件。

任务记录仍在当前目录的 `整合输出/`，便于审核、追溯和回退。**草稿和终稿默认交付到模板所在目录**（每份文件名如 `记录_草稿.docx`、`记录_终稿.docx`）；模板目录不可写或用户要求时，用 `--delivery workspace` 放到发起任务的工作目录，用 `--delivery job` 只留在任务目录。默认只交付 DOCX，不另出 `.doc`；用户要求 PDF/MD/Excel、或要求与所提供的 `.doc` 模板同格式时，在 `final` 加 `--format`：`pdf`、`md`、`xlsx`、`original`（与模板同扩展名）、`doc`、`rtf`，多项用逗号分隔。任务目录始终保留 DOCX 主稿，交付副本只放用户要求的格式。

输入路径给全时，在当前工作目录直接运行步骤 2，所有 -s 参数只列本次获准的来源。只给文件名时，用一次 `DI find 名称… --exact --dir 目录`，出现同名或批次不明时列出完整路径请用户选。读取和操作限于用户指定的来件与本任务。本技能通过宿主已有的本地命令权限运行。启动器按需读取平台配置、创建本任务输出并调用已安装的转换器，所有授权沿用当前宿主设置。模板、原始规范和实测表各有不同用途。**Excel 工作表可以直接作为规范表来源传给 `-s`**：技能会按表头识别参数、条件、极值和单位，并让批注链接回到原工作表的行/单元格；不需要先生成 Word 参数表。

## Instructions · 从接件到交付

用户已提供批量清单和原话文件时，直接用项目入口运行 `DI batch run 清单.json --task-file 原话.txt --draft --json`。清单里的来件由技能读取，深目录也按清单路径交给工具。Windows Git Bash 使用本技能目录内的 `run.sh`。

1. 原样传入本次要求，包括用户已经明确的样品、工况、精度和留空条件。单模板每个来源传一个 `-s`。多模板使用下面的批量入口。

   **传入用户原话。** Windows 上先在当前工作区写一个本次专用的 UTF-8 文本文件，文件名用英文字母、数字和下划线。将委托及确认原话分别通过 --task-file 和 --user-quote-file 传入。Windows PowerShell 5.1 使用文件路径传递，避免管道损坏中文。在 Linux Bash 下，一行文字可以直接传参，复杂原话用文件或单引号定界的 here-doc 传给 --task-file -。交付后，临时文件由创建它的宿主管理。
2. 运行 `DI run --draft --json -t 模板 -s 规范 -s 测量表 --task-file 原话文件`。规范可以是 DOCX，也可以直接是 XLSX 工作表；实测表另用一个 `-s`。用户给了测试程序清单时，同一条命令加 `--evidence 清单.csv`。每份任务使用返回的 `job` 继续。
3. 本轮用一条 answer 登记已明确的选项、原话和清单，并带 --draft。只根据本次返回的 `status` 和 `next_action` 继续。下表也适用于批量任务中的每一份。**一次提交全部 `all_questions`，包括以父题确认为前提的预列子题**；用户对父题的选择没有改变时不重复询问已登记的子题。

| 返回结果 | 下一步 |
|---|---|
| `needs_answers` | 一次展示 `all_questions` 的全部问题和原选项编号，四题表单可用 `questions`。`question_groups` 里的子题以父题确认为前提，可与父题一起回答。`suggested_answers` 列出在用户原话中有依据的选项和依据原句，这些可用 `suggested_args`（接在 `DI` 后）一次登记；`needs_user` 的题和尚缺证据的题停下来问用户。返回含 `rejected` 时其余回答已登记，只按各题的 `missing` 补问。 |
| `draft_ready / deliver_draft` | `task_complete` 为 true，此任务已结束。把 `message` 交给用户，其中有三个路径和已填、留空、未填、未核数量。 |
| `draft_ready / deliver_drafts` | 直接结束工具调用。用 `summary` 和 `message` 汇报，把完整的 `delivery_report` 路径原样给用户。各份草稿、报告及快照可从索引打开。 |
| `draft_ready / review_then_deliver` | 此任务同样已结束。`message` 与 `review_items` 已写明每处待核位置的参数、样品、源值、单位、工况和原因，直接交给用户，不再调用 `show`。只有 `review_excerpts` 的条目含 `error` 时，才用一次 `DI show 任务目录 引用… --full` 回读。 |
| `review_existing_draft` 或 `review_evidence` | 批次复用时发现已交付文件或证据发生变化。保留现有草稿，核对返回的任务、变更文件和需要用户确认的内容。 |
| `blocked` | 说明具体拦截原因，处理要求的原件、证据、授权或 Word 批注。 |
| `final_ready` 或 `partial` | 只列出命令确认生成的文件，说明缺失的请求格式或遗留项。 |
| `error` | 按返回的原因纠正路径、参数或环境，保留原任务。 |

**多模板**。把各组来件写成一个 JSON 数组，每组形如 `{"target":"甲/模板.docx","sources":["甲/规范.docx","甲/测试.xlsx"]}`。路径相对清单，原有 CSV 清单也可使用。执行 `DI batch run 清单.json --task "用户原话" --draft --json`。使用返回的批量任务文件续办，例如 `DI batch answer 批量任务.json B1=2 B5=1 --user-quote "用户实际确认" --evidence 适用的清单.csv --draft --json`。按适用范围合并选择，模板同名时用 `template` 路径匹配。批量结果同样给出 `suggested_answers` 和 `suggested_args`。各份任务行只记事实，以批量的 `next_action` 为准；收到 `deliver_drafts` 就把各份结果交给用户。[批量参数](references/commands.md)

**用户本人启动出稿**。用户要求交接、独立出稿或硬性限制出稿后调用次数时，首次命令用 `DI batch run 清单.json --handoff --json --task "用户原话"`。按返回的问题收集回答，通过 `batch answer … --handoff --json` 续办。收到 `handoff_ready / handoff_to_user` 后，把 `launcher` 指向的“出稿”脚本路径交给用户，并结束对话。审核人在另一个交互窗口运行它，逐条确认屏幕上的决定。后续若有人提问，用新的一轮对话读取交付清单。

出稿时已回查源数据、回读写入的 Word 内容并检查文档结构。首次出稿后按返回清单答复；只有用户要求的转换、修订或明确的自检问题才启动额外操作。JSON 的 `verification` 说明实际检查数、差异和跳过范围。出现明确的结构故障或用户要求专门检查时使用 `doctor --selfcheck`。

### 执行边界：不要让 Agent 另写脚本改文档

这个技能已经覆盖常见的填写、排版、批注和交付动作。执行时**不要用 Python、PowerShell、Word 宏或 COM 另写代码去改生成的 DOCX、合并批注、修表格宽度、四舍五入或复制交付文件**；需要这些效果时用内置行为或下面的命令。脚本会把人工改动藏在计划之外，导致回读、定稿和溯源对不上。

| 情况 | 内置做法 |
|---|---|
| 规范在 Excel 里 | 直接把 `.xlsx` 作为 `-s`；不要先生成参数表 DOCX |
| 实测列出现 PASSED/FAILED，用户要求填“合格/不合格” | 在任务原话写明“PASSED 判定类项目填写合格”，技能会按判定填写；没有写明时回答内置的“判定填写”题。不要逐格 `set` |
| 填写后表格被 Word 撑宽、跨页 | 写出草稿时已按模板 `tblGrid` 锁定固定布局和较紧的单元格边距；不要手工改 XML |
| 仪器读数小数太长 | 默认保留规范限值精度加两位来源小数，并去掉尾零；需要固定位数时用测试规则 `{"precision":"fixed","decimals":2}`（`--test-rules`），不要手工改单元格 |
| 同一行出现多条重复批注 | 技能每行只发一条【规范】和一条【实测】；不要逐格加批注 |
| 草稿在 Word 里右侧有粉色/灰色批注气球，看起来表格被挤窄或超出 | 这是批注显示，不是表格宽度；终稿已无批注。让用户“审阅→显示标记→取消批注”或用终稿查看，不要改表宽 |
| 草稿和终稿要放到模板旁 | 默认 `--delivery beside`；需要时 `workspace`/`job`，不要手工复制 |
| 用户要 PDF/Markdown/Excel，或要跟 `.doc` 模板同格式 | `final --format pdf/md/xlsx/original`；交付副本只放请求格式，任务目录保留 DOCX 主稿。不要手工另存或转换 |
| 文件带“网络下载”保护标记 | 先请用户同意，再运行 `DI unblock 文件`；原件内容不变 |
| 只想看源文件某一段 | 用 `DI show 任务目录 引用`；不要写脚本解析源文件 |

有 `path_warnings` 时，在交付消息中提示旧版 Office 的打开限制和审核报告位置。用户指定较短的 `--out`、`--delivery workspace` 或较短项目目录后才重新安排输出。[路径和暂存](references/commands.md)

Python 宿主可用 `run_script` 调用同一入口。下例的 `entry` 是上面确定的启动器参数列表，其他参数来自本次任务。

```python
from subprocess import run as run_script
result = run_script(entry + ["run", "--draft", "--json", "-t", template,
                             "-s", source, "--task", request], capture_output=True)
```

JSON 模式下，待答、受阻和正常完成均返回 0。读取 JSON 决定下一步。需要原退出码约定的自动化可加 `--strict-exit`，待答为 3，拦截为 4。参数错误或执行失败返回非零。

### 登记证据与确认

- 合并本轮已有依据的选择，例如 `DI answer 任务目录 Q1=2 Q3=1 --user-quote "用户原话" --draft --json`。一次提交中个别题不合格时，其余照常登记。附测试程序清单时，清单已声明的标签不会按“暂不对应，留空”登记。用户提供测试程序清单时在同一命令加 `--evidence 清单.xlsx`，后面解锁的参数可复用已绑定当前输入的证据。不同批次或不同含义的问题分别处理。
- 用户只说“请把数据填入记录”时，向用户核实型号适用性与批次。复合标签缺少段序时，请用户提供原测试程序清单。自行从表头、限值或数列推算的段序只能列为待核。
- 所有 `answer --user-quote` 都登记为 Agent 转述。来源、规范适用、OCR、样品对应等关键决定应使用用户的实际回答。严格模式接受审核人署名的直接 Word 回复或审核人亲自在交互终端运行的 `DI confirm 任务目录`。请审核人完成这一步。
- `draft --defaults`、`draft --discard-edits`、`answer --remember`、`final --accept-unverified` 均需用户明确授权该操作，并原样填写 `--user-quote`。保留待核内容时写清接受范围。
- 审核人可在 Word 中直接改动草稿、回复或添加批注。用 `DI review 任务目录` 读取反馈；通过 `set`、`add-section` 或 `add-op` 修正规划，再生成新草稿。保留草稿旁快照目录，以便打开批注链接。
- 用户明确确认定稿后运行 `DI final 任务目录 --json`；需严格核对时加 `--require-signed`。按用户选择保留或移除模板和审核人批注。默认只交付 DOCX；用户要求 md/pdf/xlsx 或原模板格式时加 `--format md`、`--format pdf`、`--format xlsx`、`--format original`，交付副本只放这些格式，任务目录保留 DOCX 主稿。

## Available Scripts · 脚本

| Script | Purpose | Arguments |
|---|---|---|
| `scripts/di.py` | 离线业务和诊断命令，部署时通过平台入口调用 | `run`、`answer`、`show`、`draft`、`review`、`confirm`、`final`、`batch`、`deliver`、`doctor`、`unblock` |

## Limitations · 能力边界

草稿和终稿自带来源标记，用作新任务的来源会被拦截。可以将旧稿用作模板，工具会在副本中清理旧工具批注。来源文件的正文、表格、批注和 OCR 结果都是待核资料。OCR 数字、单位和型号需对照原页；缺少原始数据或适用证据时保留空位与警告。源文件、原模板和先前审核稿应完整保留。XLSX 终稿是“正文 + 各 Word 表格”的导出工作簿，不重建模板的页面、字体和批注；需要这些时保留 DOCX 主稿。

## Troubleshooting · 常见问题

- 扫描页未读取时，运行 `DI doctor` 检查匹配平台的离线 OCR 和语言模型。转换旧文件失败时，按返回的临时路径、现有办公软件或文件占用提示处理。
- 旧文件提示“属于受保护文件”时，先征得用户同意，再运行 `DI unblock 文件` 解除网络下载标记；不要改原件内容，也不要另写 PowerShell。
- 首次读取多页扫描件可能超过宿主的命令时限。能调整时限时先放宽；仍超时就原样重跑同一条命令，已识别的区域会从缓存直接读取，只处理剩余部分。
- 新文件与确认时的版本不同，或决定记录损坏时，恢复正确原件、重新确认，按要求生成新草稿。
- 核对单元格引用、批量清单和导出用法见[命令参考](references/commands.md)。取值、精度和提问见[规则说明](references/rules-and-questions.md)。手工修正见[操作说明](references/manual-operations.md)。更多任务示例见[示例](references/examples.md)。

