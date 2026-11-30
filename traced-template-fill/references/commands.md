# 命令参考

`DI` 在 Windows PowerShell 中可用 `& "<技能目录>/run.cmd"`。在 Windows Git Bash 和 Linux 中可用 `bash "<技能目录>/run.sh"`。任务目录使用 `run/new` 返回的 `job` 路径。

| 命令 | 用途 | 常用参数 |
|---|---|---|
| `doctor` | 检查 Python、办公软件、PDF 库。在 Windows 上也显示安装目录和运行时缓存的权限继承状态 | |
| `doctor --project-cache 目录` | 只读检查 Windows 安装、PDF 缓存和项目缓存的权限继承 | 传入任务输出根目录下的 `_缓存`，示例见下文“Windows 缓存权限” |
| `doctor --selfcheck 文件` | 单独对 DOCX 或 XLSX 做结构自检 | 不需要 Office |
| `doctor --prune` | 使用私有离线套装预览旧版运行时。保留当前、最近、已定制、使用中和无法验证的安装 | `--apply` 执行清理 |
| `find 关键词…` | 模糊查找当前工作区或指定目录；精确查找指定工作区的所有同名文件 | `find 测量表.xlsx --exact --dir 项目目录`，可指定 `--depth` |
| `run -t 目标 -s 来源 --task "要求"` | 建任务并规划。加 `--draft` 一并生成带来源批注的首稿和审核报告，遇到待答题即暂停。加 `--evidence 清单.csv` 在首轮就登记测试程序清单，清单已声明的段序、别名、单位和工况不再提问。来源可以是 DOCX 或 XLSX 工作表；已产出的草稿路径、来源快照路径和核查数量见命令输出。 | `-s` 可重复，`--name`、`--out`、`--profile`、`--format`、`--delivery beside\|workspace\|job`（默认 beside=模板旁） |
| `new …` | 只建任务不规划（参数同 run） | `--plan` |
| `outline <任务目录\|文件>` | 提纲 | `--src S1` `--section H5` `--depth 3` `--lines 80` |
| `show <任务目录> <引用> [更多引用…]` | 按给定次序回读并去重，例如 `show <任务目录> S1:H5 S1:H6 S2:page1`。PDF 页码从 1 起，按阅读顺序显示段落、表格及 OCR 标记。另支持 `S1:T3.R2`、`S1:P8`、`S1:F2`、`S2:Sheet1!A1:D20`。 | `--rows 0-10`（表格）、`--full`、`--rows-max 40`（工作表） |
| `search <任务目录> 关键词` | 检索源文件 | `--src S1` `--top 8` `--target` |
| `figure <任务目录> S1:F2` | 导出图片（EMF/WMF→PNG） | |
| `plan <任务目录>` | 重新规划 | |
| `questions <任务目录>` | 列出待确认问题 | `--ask-json` `--all` |
| `answer <任务目录> Q1=1 …` | 记录回答 | `--remember` |
| `set <任务目录> <位置ID> "值"` | 指定内容 | `--src S1:P5` `--note 说明` `--runs` |
| `add-section <任务目录> --to 标题 --src S1:H5` | 摘入源章节 | `--replace` `--title` `--no-subheading` |
| `add-op <任务目录> JSON\|@文件` | 高级手工操作 | |
| `draft <任务目录>` | 生成带批注草稿（v1、v2…），尝试合并上一版人工修改 | `--check` 用办公软件验证；`--defaults` 仅用于已获同意的默认草稿；`--discard-edits` 仅在用户要求舍弃上版人工修改时使用 |
| `review <任务目录>` | 读取审核人批注与修改 | |
| `final <任务目录>` | 生成终稿（默认只交付 DOCX 到模板旁） | `--format original,doc,pdf,rtf,md,xlsx` 决定交付副本的格式；不写只交付 DOCX。`original`=与模板同扩展名。任务目录始终保留 DOCX 主稿。`--reviewer-comments drop\|keep` `--template-comments keep\|drop`（模板批注）；`--strip-template-comments` `--draft 指定草稿` `--accept-unverified`（带着未核项定稿，登记到 终稿遗留项.md；须用户明确同意）。终稿前会先做收件人视角检查，不通过则不出正式稿，清单见 终稿拦截清单.md |
| `confirm <任务目录>` | 审核人在自己的交互终端确认受保护问题 | 按屏幕提示逐项输入选项号，回车跳过。登记本次选项、时间、进程所属系统账户和输入指纹。 |
| `status <任务目录>` | 任务状态 | |
| `profile` | 查看/生成排版规范 | `--text "要求"` `--save 名称` `--name 名称` |
| `convert 文件 格式` | 用本地办公软件转换，默认保存到当前目录下的 `整合输出/转换_…/` | `--out 输出文件路径` |
| `unblock 文件…` | 经用户同意后解除本地来件的网络下载标记，不改文件内容；网络共享和 Office 缓存会拒绝 | |
| `batch run 清单 --draft --json` | 建立或继续多份任务，返回各份模板、来源及实际草稿路径 | 同批后续回答使用返回的 `batch` 文件。传统入口 `batch init/new/plan/answer/draft/final` 仍可使用。 |

## 批量清单

以下命令从数据目录运行，按实际技能位置替换 `DI`。检查 CSV 中每份模板的来源、批次和任务说明，再执行 `new`。后续命令中的 JSON 路径取自 `new` 输出。

```text
DI batch init --targets "记录/*.docx" --sources "规范.docx" --pair "数据/{stem}.xlsx" --task "按对应数据填入各自记录" --manifest "批量清单.csv"
DI batch new "批量清单.csv"
DI batch plan "<批量任务.json>"
```

有多份来件时，可把每份的目标、来源和任务写成 UTF-8 CSV，或按下例写成 JSON 数组。`batch run` 的相对来件路径以清单目录为基准。JSON 的 `sources` 数组逐项保留路径中的空格和分号。首次运行返回可继续使用的绝对 `batch` 路径，`jobs` 中的 J1、J2 按来件顺序对应各自的模板和来源。

```json
[
  {"target":"甲项目/记录模板.docx","sources":["甲项目/详细规范.docx","甲项目/测量 表.xlsx"],"task":"填写电特性记录"},
  {"target":"乙项目/记录模板.docx","sources":["乙项目/详细规范.docx","乙项目/测量 表.xlsx"],"task":"填写电特性记录"}
]
```

```text
DI batch run "来件清单.json" --draft --json
DI batch answer "返回的批量任务.json" B1=2 B2=2 --user-quote "审核人就这些项目作出的实际回复" --evidence "项目证据.json" --draft --json
```

`all_questions` 提供本轮全部选项以及每题所属的任务目录。按当前题目回答；来源或样品涉及多个任务时，应确认审核人的答复适用于列出的所有任务。可在项目证据 JSON 中写 `{"J1":"甲项目/程序清单.xlsx","J2":"乙项目/程序清单.csv"}`，相对证据路径以此文件的目录为基准。也可在来件清单相应行放 `evidence` 字段。只有同一程序清单确实适用于各份来件时才用共同的 `--evidence 清单.csv`。需要清单直接决定某组题时，可用裸题号如 `B3` 搭配相应证据。单项及批量使用同一套原话、指纹、适用范围和证据校验。

`needs_answers` 时按返回的下一轮题号继续。未完成的项目可与已完成的草稿并存。成功后 `draft_ready / deliver_drafts` 给出整批数量汇总，每份任务的 `draft`、`report`、`snapshots`、警告和 `review_excerpts` 可直接用于交付。相同来件清单、输出目录和参数重复运行会定位原批次。重放上一轮相同提交保留已完成的决定和草稿；输入或决定变化后重新规划。CI 可加 `--strict-exit` 区分待答和拦截。

返回已有草稿前会重新核对 DOCX 与审核报告的 SHA-256。人工改动、损坏或版本变化时，该项目返回 `review_existing_draft` 并保留文件。已登记的证据文件变动时返回 `review_evidence`；核对后可用 `batch answer 批量任务.json --evidence 项目证据.json --draft --json` 更新相应项目，其他项目保留现有草稿。

整批出稿后，`delivery_report` 指向该批在任务输出根目录内的 Markdown 交付清单，`message` 是可直接转交的摘要。清单提供各份模板、草稿、审核报告、来源快照的链接，列出实测填写、留空及其原因和待人工核对事项。中途重放同一批次会复用内容一致的清单；清单被人工修改时，程序另存新版并保留原文件。在 Windows 中，模板分处不同盘符时使用绝对文件链接。

`batch plan` 显示合并问题及所属任务。只有实际回答适用于所列的每份任务时才用 `batch answer "<批量任务.json>" B1=2` 等命令；按各任务分别核对来源或选项有差异时，用单任务的 `questions` 和 `answer`。收到实际回答后运行 `batch draft` 加批量任务 JSON。各草稿审核完成后，用同一 JSON 运行 `batch final`；查看每个任务的成功或失败信息。

## 排版

`DI profile` 查看当前规范。用 `DI profile --text "正文仿宋三号，首行缩进2字符" --save 公文` 保存用户指定的规则，核对识别结果后在 `run` 的完整命令中加 `--profile 公文`。新规范保存在工作区的 `.doc-integrator/profiles/`。内置资源为 `config/profiles/default-excerpt.json`、`config/rules/aliases.json`、`config/rules/learned.json`。

## 任务目录与交付位置
```
整合输出/
  _缓存/                      解析缓存（按文件内容哈希，多任务共享）
  <目标名>_<时间>/
    job.json                  任务信息（含 delivery）
    plan.json questions.json questions.md answers.json manual_ops.json
    审核报告.md                逐项来源/原始值/未填项/警告
    草稿/<目标名>_草稿_v1.docx  带批注草稿（v2、v3… 均保留）
    草稿/源文件快照/            源文件副本（含书签、黄色高亮），批注链接指向这里
    终稿/<目标名>_终稿.docx      DOCX 主稿，始终保留
    终稿/<目标名>_终稿.*         请求的 doc/pdf/rtf/md/xlsx 副本
<模板目录>/
  <目标名>_草稿.docx           默认交付副本（带批注，旁边有 源文件快照/）
  <目标名>_终稿.docx           默认交付副本（无批注）；请求其他格式时改为对应文件
```
`--delivery beside` 是默认；模板目录不可写时加 `workspace`（发起任务的工作目录）或 `job`（只留任务目录）。默认只交付 DOCX；`--format` 指定交付副本格式（`original`=与模板同扩展名），不写只交付 DOCX；任务目录始终保留 DOCX 主稿。XLSX 是“正文 + 各 Word 表格”的导出工作簿。手工改交付副本不会回写任务目录，下一版草稿会覆盖同名交付文件。

## 兼容性
- 读写核心只用 Python 标准库（3.10+），生成的 docx 采用 Word 自身的写法（批注、超链接、书签、表格），
  Word 2010 和隔离环境的 LibreOffice 已完成带批注的 DOC 往返与 PDF 导出。首次在收件人的 Word、WPS 或 LibreOffice 版本中使用时，请打开一份草稿，确认其批注链接能定位到配套快照。可用 `draft --check` 检查本机转换器能否打开生成的文档。
- 旧格式与导出：自动探测 MS Office（COM）→ WPS（KWps/KET COM）→ LibreOffice（soffice）；
  可用环境变量 `DI_OFFICE=word|wps|libreoffice` 指定。
  转换默认在本机短路径中执行，成功后写回目标位置。`doctor` 列出暂存目录和各后端预算。`DI_SHORT_DIR` 可指定短且可写的本地暂存根目录。`DI_OFFICE_STAGE=auto` 可在短路径来件包含相对外部链接时保留原目录供转换器读取。带网络下载标记的本地来件，在用户同意后用 `DI unblock 文件` 解除；网络共享和 Office 缓存中的文件先复制到本地项目目录。
  Windows 上预计成品或快照超过接收软件的路径预算时，`new/run/batch` 的 `path_warnings` 和审核报告会列明路径、长度与预算。需要换目录时由用户指定 `--out`。
- 控制台乱码：设置环境变量 `DI_UTF8=1` 强制 UTF-8 输出。
- 文本来源（CSV、TSV、TXT、Markdown）按 BOM、无 BOM 的 UTF-16/32、UTF-8、GB18030 的顺序识别编码，审核报告为每个文本来源列出识别结果。都识别不了时按 Latin-1 读取并在警告中列出；证据 CSV、待核清单和批量清单不做这种降级，直接报错。无 BOM 的 UTF-16 依靠字节布局识别。纯中文单行文本有时没有足够的编码线索。发现文字不符时，请另存为带 BOM 的 UTF-16 或 UTF-8，再重新读取。
- 源码运行的 `run.cmd` 依次尝试 `DI_PYTHON`、PATH 上 WindowsApps 以外的 `python.exe`、`py -3`、WindowsApps 下的 `python.exe`，每个候选都实际运行并要求 Python 3.10 及以上；不会选中当前目录里的 `python.exe`。

关键问题的 `answer` 和批量等价操作，以及 `--defaults`、`--discard-edits`、`--accept-unverified`、`--remember` 均使用 `--user-quote "用户原话"` 记录依据。每个任务写入自己的 `decisions.jsonl`。

原话也可以放在文件里传入：`new`、`run`、`batch` 用 `--task-file 文件`，`answer`、`draft`、`final`、`batch` 用 `--user-quote-file 文件`。值为 `-` 时读标准输入，一条命令最多一个参数这样用；标准输入是终端时立即报错。文件可以是 UTF-8（带或不带 BOM）、UTF-16 或 GBK；读入后换行统一为 LF 并去掉末尾换行，其余字符原样保留，因此 `--task "X"` 与内容为“X 加换行”的文件记录相同。与对应的 `--task`、`--user-quote` 同时给出，或内容为空、超过 1 MiB、含 NUL 字符时报错；`--json` 模式下错误仍以 JSON 返回。命令不会删除传入的文件。

`final --require-signed` 和 `batch final --require-signed` 会核对规范适用、来源核对、样品对应、未读取内容和 OCR 原页复核等决定。要在工作区默认启用严格定稿，可在 `.doc-integrator/preferences.json` 中设置以下字段，保留已有的其他设置。

```json
{
  "require_signed": true
}
```

普通定稿对仅由 Agent 转述的决定给出提示。严格定稿要求审核人用自己的 Word 署名在对应批注下回复“确认 N”，也可在自己的终端运行 `confirm`。Agent 请将这一步交给审核人。选项改变填写内容时，需要重新生成并审核草稿。`--accept-unverified` 仍会检查署名要求。

回执区分 `agent_relay`、`word_reply` 和 `confirm_cli`。Word 署名来自文档元数据，终端确认记录执行命令的操作系统账户。两者仅用于说明确认渠道；需要核验自然人身份时，请使用单位的签署流程。普通 `answer --reviewer` 提供的姓名归入转述。

`审核报告.md` 记录当前决定日志的链头 SHA-256，`终稿/终稿审核报告.md` 按项列出选项、方式、姓名、时间和输入指纹。备份或迁移整个任务时一并保留 `decisions.jsonl`、`decisions.head.json`、各版草稿和报告。首条新版记录把既有旧版记录的顺序和内容纳入链中。项目复用保留原任务回执依赖；原任务移动后可恢复原路径，或重新在本任务核对并出草稿。拥有整套任务写权限的人可以同时重写日志和摘要，需要外部校验时请将报告或摘要另行保管。

`DI clean [--out 输出根]` 预览可清理的共享缓存；确认所有使用方已结束后加 `--apply`。快照与历史文稿仍保留。

## 自动化调用与审核表

在 `run --draft`、`answer --draft`、`draft` 和 `final` 后加 `--json`，标准输出为一个 JSON 对象。读取 `status` 和 `next_action`。待答与业务拦截均返回 0；CI 可加 `--strict-exit`，分别返回 3 和 4。错误或部分导出失败返回 2。展示型表单使用 `questions` 的最多四题；支持长表单的宿主一次展示 `all_questions`。依 `question_groups` 将子题与父题一起呈现，按每题的 Q 编号独立作答。草稿返回后 `task_complete` 为 true，`message` 可直接转给用户；`review_then_deliver` 的 `review_items` 已带参数、样品、源值、单位、工况和原因，只有 `review_excerpts` 条目含 `error` 时才回读一次。`S1:…` 等引用可一次传给 `show`，文件路径直接打开。设置 `DI_TIMING=1` 可在标准错误读取分阶段耗时。

- `DI questions <任务> --csv 待核清单.csv` 导出当前任务的可选决定。复核人可编辑决定和备注，以 `DI answer <任务> --from-sheet 待核清单.csv --reviewer 姓名 --user-quote "审核原话" --draft --json` 导入。保留原始位置、题号、选项和版本标识。
- `DI answer <任务> Q3 --evidence 程序清单.xlsx --reviewer 姓名 --user-quote "审核原话" --draft --json` 可回答数据段归属、单位和工况。段序清单含“来源、标签、段序、测试号、参数、单位”。单位或工况清单含“来源、测试号、标签、参数、单位”或“来源、测试号、标签、参数、条件”。使用题目所指工作簿与工作表的来源标识。支持 CSV 和 XLSX。对于工作区中唯一的同名源工作簿且只有一张可见表，XLSX 表头可写成“测试名（读数.xlsx A 列标签）”。其他情形请显式提供“来源”与“标签”。从 1 开始填写段序，单个连续块内需要细分时，在“首行、末行”列给出相对行号，或在备注中写“第1~4行”。同一测试号可对应多个段。工况列登记实际施加的条件，额外的规范条件须单独核对。同一轮可写 `answer <任务> Q1=2 Q3 --evidence 程序清单.xlsx --user-quote "审核原话" --draft --json`。Q1 保存人工选项，Q3 单独关联清单哈希。也可直接附上 `--evidence 程序清单.xlsx`；引擎将各行声明登记到本任务，随输入及规则版本核对新出现的参数。更换清单时提交新版文件。值类型、极性、合格数量等结论须有独立依据。
- 任务目录下的 `facts.json` 保存本次确认和来源。审核报告按位置引用事实。产品和程序版本可在测试规则中指定。用 `--remember` 明确确认过且适用范围和选项均匹配的决定可以跨任务复用。每一批都要核对批次身份。

### 扫描与图文混排 PDF

审核报告中的 OCR 行带原页裁切图，保存在 `草稿/源文件快照/OCR/`。识别引擎按词给出置信度。低于 80/100 的数字、单位、小数点和正负号会分别标记，复核时可点开对应原图。解析相同识别像素的工作共用本机 `_缓存/ocr/`。更换识别程序、模型、语言或分辨率会重新识别。

可用以下环境变量调节一个任务对混排区域的判断。重新运行解析时会使用新设置。

| 环境变量 | 默认值 | 含义 |
| --- | --- | --- |
| `DI_OCR_NATIVE_CHARS` | 15 | 原生字符数低于该值时按稀疏文本页处理 |
| `DI_OCR_SPARSE_MIN_AREA` | 0.04 | 稀疏文本页中触发 OCR 的图像最小面积占整页的比例 |
| `DI_OCR_MIXED_MIN_AREA` | 0.25 | 混排页正文区域内，图像触发核对的最小面积占整页的比例 |
| `DI_OCR_BODY_MARGIN` | 0.12 | 混排页顶部、底部分别排除的页高比例（0 到 0.49） |
| `DI_OCR_WORKERS` | 可用 CPU 数减 1，最多 4 | 同时识别的区域数（1 到 16）。1 按 1.4.0 的方式逐个识别；任何取值的识别结果和顺序都相同。并行时每个识别进程使用一个 OpenMP 线程，用户设置的 `OMP_THREAD_LIMIT` 优先 |

原生文字和达到面积阈值的图像在正文区域重叠时，审核报告会登记该页供人工核查。

`batch draft 清单.json --jobs 2` 可让两项独立任务同时出草稿。清单有重复任务目录时会暂停。每个子任务产生独立 JSON 结果；若需要人工核对，会给出该任务的题目。未设置 `DI_OCR_WORKERS` 时，各子任务平分默认的 OCR 并发数。

OCR 结果按区域逐个写入 `_缓存/ocr/`。命令被宿主超时中断后原样重跑，已完成的区域直接读取缓存，只识别剩余部分。

`doctor --prune` 预览同一私有运行时缓存中可回收的版本。按命令提示显式应用。使用中、缺少可核验安装记录、包含本地改动以及当前和最近的一个版本均保留。

任务目录中的 `decisions.jsonl` 在收到带原话的决定时生成，每行记一条操作。`questions.md` 随规划生成，列出完整选项。终稿会对照决定日志检查相应的答复。

## 首轮问题、建议答案与逐题登记

- **首轮带出后续问题。** 规范适用或来源核对尚未确认时，引擎按“已确认”预先规划一遍，把随后会问的样品对应、数据对应、单位、工况等问题一并列出。它们在 `question_groups` 中挂在来源核对题下，题面以“（Q1 确认后生效，可一并回答）”开头。父题选“留空/待核”时，这些回答不起作用。
- **建议答案。** `suggested_answers` 每项含 `id`、`choice`、`label` 和 `basis`；`basis` 是用户原话中的原句。清单类题目给出 `evidence`，表示登记任务提到的测试程序清单即可解决。`needs_user` 是在原话里找不到依据的题，附推荐项编号，须请用户选择。`suggested_args` 是接在 `DI` 之后的参数列表，引用的原话只由依据原句组成。这些建议本身不登记任何内容。
- **逐题登记。** `answer` 一次提交多题时逐题判断。不合格的题列在 `rejected`，每项的 `missing` 写明还缺哪种答复；其余题照常登记，`accepted` 列出已登记题号。所有题都不合格时不写入任何内容。附上或已登记测试程序清单时，清单已声明的标签不按“暂不对应，留空”或“提供清单”登记，相关题号列在 `settled_by_evidence`。
- **交付说明。** 草稿返回的 `message` 是可直接转给用户的交付说明；`review_items` 逐项给出目标格、参数、样品、源单元格、源值、单位、工况、写入值和原因；`review_excerpts` 的表格摘录附表头行和行标签列。批量交付清单列出各份的待核位置。
- **查找文件。** `find` 在每个结果下列出大小、修改时间、SHA-256 前 12 位、文档修订号或版本号，以及文件名里的版本标记。同名文件内容相同时提示任选一份，内容不同时请用户按这些信息确认。

## 本地进程与权限

技能在宿主已有的权限下读取任务文件、写入交付目录，并按需调用本地安装的转换器、Tesseract 或配对的 Python。启动进程用独立参数列表，文档文字通过文件或标准输入传递。子进程只接收各自角色所需的系统及技能设置，OCR 的线程上限和批量任务的并发分配通过固定选项传递。发布工作流从上游获取构建和扫描工具。安装后的技能使用本机或离线介质中经过校验的依赖。

### Windows 缓存权限

从 1.4.3 升级后，如遇到访问被拒绝，在技能安装目录打开 PowerShell，把示例路径换成实际的项目缓存目录，再运行只读诊断。

```powershell
$projectCache = 'D:\项目\整合输出\_缓存'
.\run.cmd doctor --project-cache $projectCache
```

输出列出技能安装、配套 Python、离线运行时缓存、PDF 缓存和项目缓存，以及项目缓存下的 `models`、`media`、`conv`、`ocr`。“路径不存在”可能表示尚未使用这类缓存。“无权读取目录权限”表示当前账户无法取得权限信息。“继承已禁用”表示该目录的 DACL 受保护。“允许继承”时仍需核对父目录是否给实际运行技能的宿主账户授予了所需权限。

若要迁移，可将离线运行时的 `DI_RUNTIME_DIR`、PDF 缓存的 `DI_CACHE_DIR` 或任务的 `--out` 指向宿主可写的新位置。若要保留现有缓存，经确认父目录权限适用后，对诊断报告中受保护的专用缓存目录启用继承。以下示例仅处理项目缓存的 `models` 子目录。

```powershell
$cacheDirectory = Join-Path $projectCache 'models'
icacls.exe $cacheDirectory /inheritance:e
icacls.exe $cacheDirectory
```

权限条目中的 `(I)` 表示该条目继承自父目录。对子目录可逐个核对并处理。如果管理员已确认整棵项目缓存均可重建，且允许清除其中全部自定义权限，可改用以下操作。`/T` 将重置应用到子目录和文件，`/C` 表示遇到错误后继续，请核对输出中的失败数，再运行上面的只读诊断。

```powershell
icacls.exe $projectCache /reset /T /C
```
