# 溯源填写助手使用手册 · 1.4.4

这个技能把规范、任务书和实测数据填进一份已有的 Word 模板。项目人员提供模板、来源和填写要求，Agent 生成带逐项来源批注的 Word 草稿，审核人核对样品、单位、工况和留空原因后再定稿。第一次使用可以直接把一个平台完整包交给 Agent 配置，再用包内五份合成来件练习。

## 1. 选择场景

| 手上的来件与要做的事 | 可以交给 Agent 的任务 | 交付前由谁核对什么 |
| --- | --- | --- |
| 验证记录模板、产品规范、Excel 或 CSV 测量表 | 按参数、样品编号、单位和指定工况填实测列，给出来源位置 | 项目人员确认测量表属于本批。审核人确认样品对应关系，区分规范限值、实测读数和状态码 |
| Word 模板里的章节要求或摘录批注，配套任务书、规范 | 回读源章节或表格，把指定内容摘入目标位置并添加出处 | 审核人确认采用哪一版规范，以及摘录上下文是否完整 |
| 规范中有扫描页或图文混排 PDF | 完整包可以提取原生文字并对识别区域执行中英文 OCR，报告中提供原页裁切图 | 审核人对照原页检查小数点、负号、单位和置信度低的数字 |
| 多套模板分别对应多个项目或批次 | 用清单绑定每套模板与来源，分别出稿，再交付一份总索引 | 各项目负责人确认本项目证据。只有明确适用于多份任务的答复才能共用 |
| 已审核的草稿或带人工批注的稿件 | 读回复，按新决定更新草稿，审核完成后输出终稿 | 审核人核对人工修改和真正需要的交付格式 |

**使用边界。** 目标是已有的 Word 模板，常用目标格式为 DOCX。XLSX、CSV、TSV、TXT、Markdown、Word 和 PDF 可作为来源。旧 DOC/XLS 的转换以及额外的 DOC/PDF 导出需要目标机有可用的 Office、WPS 或 LibreOffice。只有任意主题、没有目标模板的新文档，以及以 Excel 为最终交付物的任务，需要选用其他工作流。模板里没有对应位置、来源缺记录或证据互相冲突时，由审核人决定补充材料或留空。项目若要求全程内网，宿主 Agent 的模型服务也须部署在内网。

## 2. 把一个文件交给内网 Agent 安装

| 目标机 | 发给 Agent 的一个完整附件 | 解开外层后应看到 |
| --- | --- | --- |
| Windows x64 | `traced-template-fill-1.4.4-win64-agent.zip` | `traced-template-fill/SKILL.md`、`run.cmd`、`payload.zip`、`payload.sha256` |
| GNU/Linux x86_64 | `traced-template-fill-offline-linux-x86_64.tar.gz` | 同名技能目录，内有 `SKILL.md`、`run.sh`、`payload.tar.gz`、`payload.sha256` |
| GNU/Linux aarch64 | `traced-template-fill-offline-linux-aarch64.tar.gz` | 同上。用 `uname -m` 核对架构，两个 Linux 包都要求 glibc 2.28 或以上 |

把相应文件拖进**目标项目会话**，附上这句话即可。

> 请把附件中的 traced-template-fill 离线配置到当前项目。用包内启动器跑 doctor，告诉我技能安装在哪个目录、实际用了哪个 Python、PDF 读取和渲染是否可用、中英文 OCR 是否就绪，以及本项目的新会话能否发现这个技能。

**一个 Windows 实例。** 项目为 `D:\验证项目`，宿主为 Claude Code。Agent 把外层 ZIP 展开到 `D:\验证项目\.claude\skills\`，保留归档内的 `traced-template-fill\` 层级。它从项目根目录运行以下命令。首次启动器会校验本地载荷、部署配套解释器再运行诊断。再次执行可复用同一运行时。

~~~powershell
$skillDir = Join-Path $PWD '.claude\skills\traced-template-fill'
& (Join-Path $skillDir 'run.cmd') doctor
~~~

Codex 的项目目录为 `.agents/skills/traced-template-fill`。在 Linux 上从项目根目录运行 `sh "$PWD/.agents/skills/traced-template-fill/run.sh" doctor`。若宿主只能执行本地命令，把整个技能目录放到指定位置并调用启动器的完整路径即可。验收分两步：先看 `doctor` 输出的版本、解释器和各组件，再开一个项目新会话核对技能名。仅支持聊天且不能读附件、写项目或执行命令的 Agent，需要使用者或管理员完成部署。

仓库导出的源码 ZIP 需本机已有 Python 3.10+，没有随包离线运行时。单独一个 `SKILL.md` 只含指令。文件名带 `runtime` 的拆分包用于组织配对安装，需同一构建的源码包、安装器和校验清单。离线完整包及其部署说明都在交付目录内，配置过程中无需临时上网安装 Python 或 OCR。[部署命令与受限账号配置](README.md)

## 3. 跑通一个电特性记录

随包练习的产品代号为 DEMO4100，批号为 L261130。以下五份材料均为合成数据，可直接用于内网验收。[模板](examples/demo4100/验证记录模板.docx) · [详细规范](<examples/demo4100/DEMO4100 详细规范.docx>) · [测量表](<examples/demo4100/DEMO4100 L261130 测量表.csv>) · [填写委托](examples/demo4100/任务.txt) · [供审核人核对的采集说明](examples/demo4100/本批采集说明.txt)

**发给 Agent 的业务委托。** 指定模板，把规范和 CSV 作为两个来源，把采集说明留给审核人核对归属和单位。

> 请填写 DEMO4100 本批电特性记录，按样品号对应实测列，只使用中间电压 _Vnorm。没有实测依据的项目留空。生成带来源批注的草稿给我审核。

以下 Windows 命令从项目根目录执行，沿用上一步的 Claude Code 安装目录。在 Codex 项目将第一行改为 `.agents\skills\traced-template-fill`。运行保持当前工作目录为项目根，示例默认写到这个项目的 `整合输出\`。

~~~powershell
$skillDir = Join-Path $PWD '.claude\skills\traced-template-fill'
$di = Join-Path $skillDir 'run.cmd'
$case = Join-Path $skillDir 'examples\demo4100'
$env:DI_UTF8 = '1'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$result = & $di run --draft --json -t "$case\验证记录模板.docx" -s "$case\DEMO4100 详细规范.docx" -s "$case\DEMO4100 L261130 测量表.csv" --task-file "$case\任务.txt" | ConvertFrom-Json
$result.status
$job = $result.job
$result.all_questions | ConvertTo-Json -Depth 8
~~~

1. 第一次返回 `needs_answers`。本例 Q1 核对测试来源是否属于本批，Q2 核对单位。审核人可以从采集说明确认测试表属于 L261130，VREF 用 V、FCLK 用 MHz。实务中以屏幕列出的题号和选项为准。
2. 审核人作答后，将**本人实际回复**保存为项目根的 UTF-8 文件 `answer.txt`。本例可明确表达“Q1 选 2，Q2 选 2。所用测试数据属于本批。VREF 的单位为 V，FCLK 的单位为 MHz。”从其他项目复制同一句话不能证明批次归属。用同一个 `$job` 续办。

~~~powershell
$draft = & $di answer "$job" Q1=2 Q2=2 --user-quote-file "$PWD\answer.txt" --draft --json | ConvertFrom-Json
$draft.message
~~~

3. 打开返回的草稿，对照 `审核报告.md` 的“逐项来源”。CSV 样品顺序为 **2#、1#**，模板顺序为 **1#、2#**。报告用 `S2` 表示第二份来源。可从项目终端运行 `& $di show "$job" 'S2:Sheet1!B2:C4' --full` 查阅源表，或从 Word 来源批注打开随草稿交付的快照。

| 核对项 | 1# 样品列 | 2# 样品列 | 采用的依据 |
| --- | ---: | ---: | --- |
| 参考电压 VREF，单位 V | 2.41 | 2.53 | `VREF_Vnorm`，1# 取 C2，2# 取 B2 |
| 时钟 FCLK，单位 MHz | 75 | 76 | `FCLK_Vnorm`，1# 取 C4，2# 取 B4 |
| 通道电阻 RIN | 留空 | 留空 | 本批无 RIN 记录，不能用规范值代填 |

4. 把草稿、审核报告和源文件快照交给审核人。审核人可在 Word 对相应“Word 核对 Q…”批注**直接回复**“确认 N”，其中 N 是该题选项号，保存并关闭草稿。另一个入口是审核人在自己的交互终端运行 `confirm`，逐项输入屏幕选项。若新选择改变填写内容，请重新出稿并审核。
5. 审核人同意定稿后，以下命令读取审核回复并生成严格终稿。本例在 Q1 仅有 Agent 转述时返回 `blocked`；收到审核人的直接回复后返回 `final_ready`、`next_action=deliver_final`，实际生成文件列在 `files` 中，报告列在 `report` 中。组织需要核验自然人身份时，沿用本单位签署流程。

~~~powershell
& $di review "$job"
& $di final "$job" --require-signed --reviewer-comments drop --json --strict-exit
~~~

## 4. 去哪里取文件

输出根默认是**运行命令时的工作目录**下的 `整合输出/`。例如从 `D:\验证项目` 启动，会得到 `D:\验证项目\整合输出\验证记录模板_<时间>\`。在首次 `run` 加 `--out "D:\交付\L261130"` 可以另定输出根。后续命令把返回的 `job` 完整路径传回去。不要从模板位置、技能安装位置或日期猜目录名。

| 位置（除首行外均相对本次任务目录） | 何时产生、用于什么 |
| --- | --- |
| 输出根的 `_缓存/` | 多个任务共享的解析和转换缓存，按需含 `models/`（解析模型）、`media/`（媒体）、`ocr/`（识别结果）等。业务交付从任务目录取 |
| `job.json` | 建任务时登记模板、来源和任务配置；续办、审计和定位输入时使用 |
| `plan.json` | 保存填写计划、来源对应及警告，重规划时更新 |
| `questions.json`、`questions.md` | 机器可读及人工可读的待核问题与选项 |
| `answers.json`、`facts.json` | 保存已选答案，以及确认事实适用的来源和范围 |
| `decisions.jsonl`、`decisions.head.json` | 前者保存审核原话、确认渠道与输入指纹，后者保存日志链头。报告中的“决定日志链头 SHA-256”对应已提交末条记录的 `hash` 和链头文件的 `hash`。严格定稿和迁移任务时一并保留 |
| `decisions.lock`、`draft.lock` | 协调同时读写决定和草稿的任务锁 |
| `manual_ops.json` | 执行手工指定位置、摘录等操作时保存指令，供重新出稿使用 |
| `草稿/<模板名>_草稿_v1.docx` | 第一版带来源批注的 Word，后续版本依次为 v2、v3 等，给审核人使用 |
| `草稿/源文件快照/` | 保存本轮引用的来源副本。Word 来源可带定位书签和高亮；扫描资料按需附 `OCR/` 裁切图。转交草稿时保留相对位置 |
| `草稿/.原始/`、`草稿/.快照书签.json` | 保留合并人工编辑用的草稿基线和快照书签记录，供后续出稿使用 |
| `草稿/.tmp/`、`终稿/.待检查/` | 工具按需暂存出稿或定稿检查中的中间文件；交付路径以命令返回为准 |
| `审核报告.md` | 本轮填了哪些值、来自哪里、哪些格留空及原因。和草稿、快照一起交付审核 |
| `终稿/<模板名>_终稿.docx`、`终稿/终稿审核报告.md` | 已成功定稿的主文件及该轮审核回执摘要。需要 PDF、DOC、RTF 或 Markdown 时在 `final` 用 `--format` 明确请求，按返回的实际文件交付 |
| `终稿拦截清单.md`、`终稿/终稿遗留项.md` | 接收端检查拦截时查看任务根的清单；审核人明确接受带未核项定稿时查看终稿目录内的遗留说明。它们按条件出现 |

**审核交接。** 给审核人的是对应版本的草稿、`审核报告.md`、`草稿/源文件快照/`。给最终收件人的是本轮 `files` 列出的终稿与约定的报告。若要换机器继续办同一任务，备份整个任务目录，并保持登记来件及其路径可访问；只传 Word 无法恢复问题、原话和回执。

## 5. 多套来件与常见返回结果

例如两个项目各有同名模板和自己的测量表，可在项目根保存 UTF-8 的 `来件清单.json`。每行相对路径从清单所在目录解析。

~~~json
[
  {"target":"甲/记录模板.docx","sources":["甲/详细规范.docx","甲/本批测量表.xlsx"],"task":"填写甲项目本批实测列，缺记录留空"},
  {"target":"乙/记录模板.docx","sources":["乙/详细规范.docx","乙/本批测量表.xlsx"],"task":"填写乙项目本批实测列，缺记录留空"}
]
~~~

从项目目录执行 `& $di batch run ".\来件清单.json" --draft --json`。用返回的 `batch` 续办；给具体项目补材料时先核对 J1、J2 与模板路径。整批草稿完成后，`delivery_report` 指向一份 Markdown 总索引，包含每份模板、草稿、报告和来源快照。需要审核人独立操作并留存确认时，用 `batch run ... --handoff --json`，在 `handoff_ready` 后将返回的 `launcher` 交给审核人在独立终端运行。

| 返回的状态或动作 | 接下来怎么做 |
| --- | --- |
| `needs_answers` | 展示当前 `all_questions` 和原选项，记录审核人的实际答复；如某题被拒绝，依 `missing` 补充依据 |
| `draft_ready` | 交付 `message` 中的实际路径。如果动作为 `review_then_deliver`，一并列出 `review_items` 的待核项 |
| `review_existing_draft`、`review_evidence` | 已交付文件或所用证据变化，保留原稿，与负责人核对变更后续办 |
| `blocked` | 查看返回的原因及清单，补原件、回执或签审。严格定稿时 Agent 的转述无法代替审核人本人回复 |
| `partial` | 有请求格式未交付，先看已成功的 `files` 和逐项原因。补齐转换器、调整目标路径或改正格式后再定稿 |
| `final_ready` | 交付本轮确认写出的文件和报告 |
| `error` | 保留已有任务，查看输入路径、参数或环境的具体报错 |

自动化读取 JSON 的 `status` 和 `next_action`。加 `--strict-exit` 后待答返回 3、业务拦截返回 4，错误或部分导出失败返回 2。完整包首次使用可用同一份示例验收三个结果：待答题保留真实选择权，四个实测值和两个空格正确，未签的严格终稿被拦截。

## 6. 从早期 1.4.4 分支包升级时怎样复验

早期分支提交 `ced03fa2` 和本次修订的技能版本都显示 1.4.4。核对收到的外层归档 SHA-256 和对应构建的 `.sha256` 清单，可以区分两次交付。以下问题涉及部署说明、正式安装和定稿结果，不需要重做规范或测量来件。

| 早期包怎样出现问题 | 此次修复 | 内网验收方法 |
| --- | --- | --- |
| Windows 按完整包示例展开到项目 `.claude/skills`，后文却调用 `.agents/skills` 下的启动器；配置成功后第一次业务指令找不到文件 | 部署示例从选定宿主计算一次技能目录；后续诊断和业务命令都沿用这个目录 | 在空项目只放一份附件，执行第 2、3 节。`doctor` 就绪后同一入口应返回本例的 `needs_answers` |
| 正式安装源码包与配套运行时时，只设置 `DI_CACHE_DIR` 仍选系统默认缓存；在缺少 `LOCALAPPDATA` 的 Windows 服务账号下，明确传入运行时目录也可能提前报错 | 正式安装器及其引导入口优先使用 `DI_RUNTIME_DIR`，其次 `DI_CACHE_DIR/offline`，再查询用户默认目录 | 在空目录选择一个可写缓存，冷启动后核对 `doctor` 的解释器路径；Windows 没有这三个环境变量时，完整包通过系统查询本用户的数据目录。同一项目再次安装应复用运行时。同时设置两个变量时检查 `DI_RUNTIME_DIR` 生效 |
| 严格定稿后请求 `--format "docx, .MD"`，只生成 DOCX 仍报成功；请求 `md,xlsx` 时同样没有说明 XLSX 未交付 | 统一处理单项命令、批量清单和旧任务中保存的格式，格式名去除首尾空白、前导点并转小写。逐项登记未支持或未成功的格式 | 用已通过审核的任务试这两组参数。前者的 `files` 应含 DOCX 和 Markdown；后者应报告 `partial`、指出 XLSX，并列出已有 DOCX 与 Markdown |
| Markdown 的目的位置已被同名目录占用时，DOCX 已写出，早期命令只返回笼统错误，接收方看不到可交付文件 | 单项导出失败保留已成功的文件，在结果及审核报告登记失败原因。自动化可用退出码识别不完整交付 | 在测试任务中使用一个被目录占用的 Markdown 目的位置。核对返回的 DOCX 仍可打开、`files` 与磁盘一致，修正目的位置后重试 |
| Word 正文中的 m²、下标 max 导出为 Markdown 时变成 m2、Vmax，技术含义可能变化 | 正文和表格统一使用同一段落转换逻辑，保留上下标 | 在 Word 正文和表格中输入 m 加上标 2、V 加下标 max。检查 Markdown 原文分别为 `m^{2}`、`V_{max}`；显示效果取决于阅读器 |
| CSV 快照链接带有 Excel 定位片段，草稿报告承诺跳到黄色高亮，还把工况归纳写成了委托人的原话 | 按实际快照格式生成链接。CSV、TSV 链接打开整份快照，用批注中的来源编号和行列核对；工况归纳标为条件 | 用第 3 节生成报告。打开 CSV 快照，按批注引用的 C2、B2、C4、B4 对照样品编号与数值。报告中的委托引文应与原话一致 |

管理者排查源码时，部署逻辑在仓库 `tools/offline/deploy.py`、`deploy-install.ps1` 和 `deploy-install.sh`；定稿格式登记在 `scripts/dilib/filetypes.py`，消费端包括 `job.py`、`batch_workflow.py`、`finalize.py` 和 `cli.py`；Markdown 正文转换位于 `export_md.py`。随包手册和五份演示来件由完整包构建器逐项选入外层归档，展开后即可阅读和使用。
