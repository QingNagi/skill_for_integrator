# traced-template-fill 内网使用手册

模板、来源、审核与定稿的完整操作示例，以及各输出文件的位置和用途，见[使用手册与完整示例](guide.md)。

收到本平台的完整包后，Agent 可以直接在本机或内网项目中配置技能，并用包内启动器完成离线验收。组织正式部署按“正式安装”使用分别核验的技能包和同平台运行时包。SkillSpector 门禁覆盖独立技能包。

**把规范、任务书、测试表或扫描 PDF 的内容填进 Word 模板。** Agent 先生成带来源批注的草稿，供你核对，再根据你的确认生成终稿。Windows x64、GNU/Linux x86_64 和 ARM64 自部署套装均包含 Python、PDF 读取组件和简体中文、英文 OCR 模型。第一次运行实际任务时自动部署，以后同一用户复用已就绪的同版本环境。

## 收到一个技能附件时

可以把对应平台的一份完整归档交给能读取附件、写入当前项目并执行本地命令的 Agent，附一句“请在当前项目离线配置这个技能，并报告验收结果”。Agent 按归档内的文件判断下一步。

| 归档中的内容 | 操作 |
|---|---|
| `traced-template-fill/SKILL.md` 旁有 `payload.zip`、`payload.sha256` 和 `run.cmd` | Windows x64 完整包，按下面的 PowerShell 示例配置 |
| `traced-template-fill/SKILL.md` 旁有 `payload.tar.gz`、`payload.sha256` 和 `run.sh` | GNU/Linux 完整包，按下面的 shell 示例配置。确认 `uname -m` 与包的 x86_64 或 aarch64 相符，`getconf GNU_LIBC_VERSION` 至少为 2.28 |
| `traced-template-fill/SKILL.md` 旁有 `scripts/di.py` 和平台启动器 | 源码 ZIP，以相同目录结构解包，使用本机 Python 3.10+，执行 `doctor` 检查本机能力 |
| 只有 `SKILL.md`，或归档只含 `traced-template-fill/offline-runtime/` | 单页指令缺少程序，需补完整包或源码 ZIP。单独的 runtime 需补同一构建的源码 ZIP、安装器和清单，见“正式安装” |

完整包只需展开外层归档。保留 `payload.*`、启动器和 `SKILL.md` 的相对位置。目标目录是当前项目宿主的技能目录，Claude Code 选 `.claude/skills`，Codex 选 `.agents/skills`。没有技能发现机制的 Agent 可将整目录放在用户指定位置，用完整路径调用启动器。若目标已有同名技能，相同内容可直接复验；内容不同需保留旧目录并按下方正式安装流程迁移，或另选独立项目验收。

以下示例从本次业务项目根目录执行。把 `$archive` 或 `archive` 改成实际收到的附件路径，例如 Windows 1.4.4 的交付件也可能叫 `traced-template-fill-1.4.4-win64-agent.zip`。Windows ZIP 以 Claude Code 为例。

~~~powershell
$archive = 'D:\交接\traced-template-fill-offline-win64.zip'
$skills = Join-Path (Get-Location) '.claude\skills'
$skillDir = Join-Path $skills 'traced-template-fill'
if (Test-Path -LiteralPath $skillDir) { throw "目标已有技能，请先核对：$skillDir" }
Expand-Archive -LiteralPath $archive -DestinationPath $skills -ErrorAction Stop
& (Join-Path $skillDir 'run.cmd') doctor
if ($LASTEXITCODE -ne 0) { throw "技能验收失败，退出码 $LASTEXITCODE" }
~~~

GNU/Linux 完整包以 Codex 为例。

~~~sh
archive="/交接/traced-template-fill-offline-linux-$(uname -m).tar.gz"
skills="$PWD/.agents/skills"
skill_dir="$skills/traced-template-fill"
if [ -e "$skill_dir" ] || [ -L "$skill_dir" ]; then
    printf '目标已有技能，请先核对：%s\n' "$skill_dir" >&2
    exit 1
fi
mkdir -p "$skills" && tar -xzf "$archive" -C "$skills" && sh "$skill_dir/run.sh" doctor
~~~

上述操作只在选中的宿主目录配置技能。若明确要求该账号的所有项目都能使用，Windows 在计算 `$skillDir` 前改用 `$skills = Join-Path $env:USERPROFILE '.claude\skills'`，Linux 在计算 `skill_dir` 前改用 `skills="$HOME/.agents/skills"`。换宿主时使用该宿主的技能目录。项目级与用户级同名技能并存时，在目标会话核对其实际选用的目录。

首次调用 `doctor` 就会校验并部署本地载荷，后续调用复用该运行时。核对诊断中的技能版本、Python 路径、PDF 文本和渲染后端、OCR 状态；缺少项目要求的能力时记录原始报错。源码模式可单独交付 DOCX/XLSX 与文本功能。重新打开本项目会话，在宿主技能列表核对 `traced-template-fill`。最后报告安装位置、实际可用功能及宿主是否已发现技能。

## 选择离线包

旧版 Windows 完整包曾得到 `CRITICAL / DO_NOT_INSTALL`。更换 PDF 引擎后的套装按各自 SHA-256 单独验收，部署方可将技术验收记录与对应包的安全评审一起核对。下列步骤用于功能验收及通过组织审核后的部署。[发布评审说明](https://github.com/QingNagi/skill_for_integrator/blob/main/qa/README.md)

## 正式安装

取得同一构建的技能 ZIP、本机 CPU 对应的 runtime 包、安装脚本、共用的 deploy.py 和 SHA256SUMS 清单，放在同一交付目录。从可信发布渠道核对清单及所用脚本的摘要。安装只需当前用户权限。

~~~powershell
& 'D:\交接\install.ps1' -ProjectRoot 'D:\验证项目'
~~~

~~~sh
sh /交接/install.sh --project-root /工作/验证项目
~~~

Windows 也可在交付目录的 cmd 窗口运行 `install.cmd -ProjectRoot D:\验证项目`。该入口沿用本机配置的 PowerShell 执行策略，安装过程仍核对 SHA-256。单位限制本地脚本执行时，请由管理员使用其批准的部署方式。

两个命令都指定已有项目目录。需要当前账号的所有项目共用时，使用 `-User` 或 `--user` 选择主目录。已有 Python 3.10+ 且只需源码能力时加 `-SourceOnly` 或 `--source-only`。双包安装可在没有系统 Python 的机器上从已校验的运行时提取解释器。

在选中的项目根或用户主目录下，源码安装在 `.agents/skills/traced-template-fill`，`.claude/skills/traced-template-fill` 是指向它的 Windows 目录联接或 Linux 相对符号链接。技能目录中的每个文件均与源码 ZIP 比对。同一范围的 `.traced-template-fill/` 保存运行时入口与备份。安装器依次选用 `DI_RUNTIME_DIR`、`DI_CACHE_DIR/offline`、系统用户数据目录中的 `traced-template-fill/offline`，最后从宿主入口执行 `doctor`。自定义缓存使用技能目录之外可写且允许执行程序的绝对路径。

安装器在选定范围内检查旧名称和旧版本，整目录备份到 `.traced-template-fill/backups/<时间与编号>/`，打印每个原位置与备份位置。自定义规则和排版配置随目录保留。项目安装发现用户目录的另一份技能时打印位置。需要沿用的排版规范可从备份复制到项目的 `.doc-integrator/profiles/`。学得的映射可合并到 `.doc-integrator/learned.json` 的 `answers` 字段。同一版本重复安装会复用现有入口。

重新开启 Claude Code 或 Codex 会话后查看技能列表。Hermes 需要信任当前项目。Copilot CLI 可用 `/skills reload`，OpenCode 重启后更新列表。

| 机器条件 | 需要交给 Agent 的内容 | 可用功能 |
|---|---|---|
| 新电脑，需要扫描件识别 | 技能 ZIP + 对应平台运行时，或本地完整验收包 | Word/Excel 输入、PDF 文字、表格、页面渲染、中英文扫描件 OCR |
| 已有 Python 3.10+，仅处理 DOCX/XLSX | 技能 ZIP | 新版 Office 文档读写、来源快照及审核 |
| 已有 Python，只需可选中的 PDF 文字 | 技能 ZIP + 精简依赖 ZIP | 根据依赖包 README 使用离线 wheel；图片和扫描页仍需完整 OCR 运行时 |
| 需要旧 DOC/XLS 或 PDF 导出 | 以上部署加本机可用的 Office、WPS 或 LibreOffice | 格式转换；Linux 使用本机 LibreOffice |

技能与运行时需来自同一构建，配对校验失败时，重新取得匹配的两个包。Windows、Linux 的 CPU 指令和动态库不同，因此使用不同运行时。业务规则、调用命令和生成的 Word 格式相同。部署单位可分别审查技能 ZIP 和原生依赖。Windows 运行时带 CPython 官方 SPDX 和签名材料；各平台都有 CycloneDX 清单。源码与组织签发的安装批准应分别核验。

三种机器共用同一个 skill 和同一套文档命令。把下载目录交给 Agent，让它识别系统和 CPU 后选择对应文件。

| 目标机 | 文件 | 首次及后续入口 |
|---|---|---|
| Windows x64 | `traced-template-fill-offline-win64.zip` | `run.cmd` 或 PowerShell 的 `run.ps1` |
| GNU/Linux Intel 或 AMD，`uname -m` 显示 `x86_64` | `traced-template-fill-offline-linux-x86_64.tar.gz` | `bash run.sh` |
| GNU/Linux ARM64，`uname -m` 显示 `aarch64` | `traced-template-fill-offline-linux-aarch64.tar.gz` | `bash run.sh` |

Linux 原生 PDF/OCR 库要求 glibc 2.28 或更高。可用 `getconf GNU_LIBC_VERSION` 核对。Linux 旧版办公格式和 PDF 导出使用目标机已有的 LibreOffice。

**输入文件放哪里。** 模板和来源可放在不同盘符或目录。给完整路径，或给相对于当前项目的路径，如 `第二批/测量表.xlsx`。只给文件名时，Agent 会在指定工作区递归查找；同名且批次不明确时，会列出路径请你选，选定后才开始处理。默认输出在发起任务时当前工作目录下的 `整合输出`；可用 `--out` 指定另一个可写目录。

**SHA-256 用在哪。** 分发包旁的 `.sha256` 供 Agent 在拷贝后核对。Linux 可在两份文件所在目录执行 `sha256sum -c 文件名.tar.gz.sha256`；Windows 用 `Get-FileHash -Algorithm SHA256` 与清单比对。包内摘要供启动器验证载荷、识别同版本安装。校验值从可信发布位置取得。

## 运行项目的技能

在刚才的终端中，沿用安装时的技能目录。新开终端时，把 `$skillDir`（Windows）或 `skill_dir`（Linux）设为实际安装目录的绝对路径，再进入业务项目运行。模板、来源和输出的相对路径都按发起命令的工作目录解析。

~~~powershell
& (Join-Path $skillDir 'run.cmd') run --draft -t '.\验证记录.docx' -s '.\测试数据.xlsx' --task '先生成草稿'
~~~

~~~sh
sh "$skill_dir/run.sh" run --draft -t '/模板/验证记录.docx' -s '/来件/扫描规范.pdf' --task '先生成草稿'
~~~

核对草稿和审核报告。含扫描数据时对照 PDF 原页复核数字和单位。审核人保存并关闭草稿后，助手可按批注修改或定稿。

**怎样回答来源和测量问题。** 型号不一致时，分别确认规范是否适用、原始测量表是否属于本批。可引用本轮题号逐项答复，例如“Q1=2，Q2=1”，实际选项以屏幕为准。复合测试标签需要段序时，直接给收到的原测试程序清单的路径。把清单放在来件目录，保留原文件和审核状态。任务目录中的生成文件及注明待审核的推导表不能作为已核实的程序依据。

合并的 offline 套装可解到独立工作目录进行兼容验收，Windows 使用其中的 `run.cmd`，Linux 使用 `sh run.sh`。旧的同目录配对入口仍支持将两件归档解到独立目录后直接调用。

## 由审核人启动批量出稿

需要严格控制出稿后模型成本的批次，向 Claude 或 Codex 说“请用交接模式准备这批任务，我退出对话后亲自出稿”，并给出各组模板、原始来源和适用的程序清单。Agent 会合并提问。问题答齐后，它会返回本批专属的封存清单和启动脚本。此时还没有生成本批草稿。

1. 等规划对话结束，记录返回的完整路径。Windows 双击本批的 `出稿.cmd`。Linux 在独立终端运行 `sh "/实际返回的路径/出稿.sh"`。两个入口都使用封存时已就绪的 Python 和同一个 `di.py deliver`。
2. 核对终端逐项列出的任务、型号、样品、原话和选项，按屏幕提示确认或拒绝。只有你确认的受保护决定才登记为 `confirm_cli`。原件、证据或答案发生变化时，根据提示回到规划步骤核实并重新封存。
3. 打开终端给出的交付清单。每份模板对应的草稿、审核报告、来源快照、实测填入与留空数量、仍需人工复核的原因都在其中。需要问 Claude 时另开对话并提供清单。草稿审核和最终定稿继续使用原有流程。

出稿阶段由本地程序控制。规划会话已经结束、由审核人另行启动时，该会话在出稿后的工具调用数为 **0**。直接在普通对话里让 Agent 生成草稿时，模型仍可自行复查，按实测次数统计。终端确认能区分确认渠道。组织身份和电子签名沿用单位自己的流程。

封存清单绑定本机原件、证据和运行时的位置。请在封存的机器和项目路径启动出稿。换机时在目标机安装套装，用相同原件重新规划并封存。已完成的草稿与相邻的来源快照一起复制，可保留相对来源链接。

## 什么时候需要 OCR

| 来源内容 | 没有 OCR 时 | 完整套装的处理 |
|---|---|---|
| Word 正文、原生表格、Excel 单元格、CSV、TXT、Markdown | 可直接读取文字和数值 | 用文档结构定位来源，保留引用 |
| 带文本层的 PDF | 可直接提取正文，表格还原取决于原文件布局 | 优先保留原生文字和定位 |
| 只有像素的扫描 PDF | 可以定位到页，但搜索、摘抄和填表会缺少图中的文字 | 本地识别中英文，结果附原页页码和 OCR 标识 |
| 同一页有原生页眉、正文为扫描图 | 页眉可能读得到，正文仍可能遗漏 | 对命中检测条件的大块扫描区域补识别；小图、复杂拼版仍需检查原页 |
| 扫描表格、手写值、低清图片 | 缺少可靠的字段和值对应关系 | 识别文字行；复核表头、行列、单位、小数点和负号后再填入 |
| Word 内嵌截图、单独的照片 | 不能直接提取图片里的文字 | 可把相应内容转成逐页 PDF 后识别，或提供可检索原文 |

例如，规范中“≤ 0.05 mA”和“≤ 0.5 mA”只差一个零。即使成功识别，也要核对原页，不能据此自动判定合格。遇到未读页或识别失败，助手会登记缺口，由你补充清晰版本或确认处理方式。

## 怎样核对实测值

拿到旧成品做对照时，请一并提供本批原始测试表、型号和批号、样品号、测试条件及单位。可以把测试程序的标签和分段说明作为来件。技能按样品编号定位源列；即使两列顺序互换，也要指回对应样品。相同路径同时由目录和文件参数传入时只处理一次，不同文件夹的同名文件各有自己的来源编号。

例如，任务要求只取中间电压，表中既有 `Vnorm` 又有未标电压的项目。后者需要核实测试条件。若速率栏的原始结果是 `1`、规范下限是 `800 Mbps`，请提供仪器状态码含义和测试档位；取得实测速率前，该栏应保留待核。报告区分原始数值、状态、规范限值和缺失证据。

一批待确认问题可以一次回答。同一任务只重算一次。问题给出后若替换过模板或来源，请重新查看问题。生成草稿后若输入有变，需重新出草稿并审核。审核报告里的来源链接可用于检查具体样品、单位、原始区间和条件。

## 首次部署与重复使用

| 运行时机 | Agent 的入口会做什么 |
|---|---|
| 第一次执行 | 在当前用户的版本缓存中查找对应载荷摘要。缺少就绪环境时，校验本地载荷并暂存展开。用内置 Python 实际读取文本页和双语扫描页，自检成功后执行原命令。 |
| 以后再次执行 | 检查就绪标记和必需文件。同版已就绪就直接执行，跳过安装、整包解压和首次安装自检。 |
| 首次部署中断 | 本次命令报告失败。修复磁盘、写权限或文件问题后重试，未通过自检的临时目录不会被当作成功安装。 |
| 换电脑、账号或发布包 | 新电脑或账号需要自己的环境。不同载荷有独立版本目录；已有项目技能带有自定义规则时先保留原目录，再迁移需要的规则。 |

Windows 的本机缓存位于 `%LOCALAPPDATA%\traced-template-fill\offline\` 内按载荷摘要分开的版本目录，目录名使用摘要前 24 位，就绪标记保存完整摘要。在多个项目调用同一个完整包入口时，它们复用该缓存。迁移项目可从两个宿主入口调用同一版本。

## 能力与依赖

| 功能 | 离线依赖 | 使用条件 |
|---|---|---|
| DOCX 读取、填表、批注、来源快照、草稿/终稿、自检 | 随包 Python 3.14.10 和技能脚本 | 无需安装 Office 即可生成 DOCX；人工审阅时用能显示批注的阅读器 |
| XLSX 数据、CSV、Markdown、TXT 来源 | 随包 Python | XLSX 在本套装中作为来源，目标模板为 Word |
| PDF 原生文字、图形和表格读取 | pdfplumber、pdfminer.six、pypdfium2，文本兜底用 pypdf | 原生文字带页码；合并表头和无框线表格请对照原 PDF |
| 扫描 PDF 中英文识别 | 随包 Tesseract 命令行、`chi_sim` 和 `eng` 模型 | 扫描页和部分混排区域在本机识别，低置信度的文字和数字会标记复核。分值反映识别器信心，所有测量值均须核对原页 |
| 旧版 .doc/.xls 输入、输出 .doc 或 PDF | 目标机已有的 Word/Excel、兼容 WPS 或 LibreOffice | 按约定由现有办公软件承担转换。没有转换后端时请提供 DOCX/XLSX；可正常交付 DOCX |
| Agent 理解请求、读取本地文件和运行命令 | 内网可用的 Agent 与模型 | 部署包提供技能运行环境；Agent 服务、模型及其访问权限由内网提供 |

Windows x64 套装支持原生 `run.cmd`；使用 `run.ps1` 时需要 Windows PowerShell 5.1 或 PowerShell 7，且组织策略允许执行相应本地脚本。不同办公软件对旧格式、字体和批注的显示可能不同，首次换环境时宜打开实际模板生成的草稿核对。

## 常用操作

在 PowerShell 中，从项目根目录可直接调用已解压的入口。Claude Code 项目把第一行的 `.agents` 换成 `.claude`。文件路径按当前工作目录解释。

```powershell
$di = (Resolve-Path '.\.agents\skills\traced-template-fill\run.cmd').Path
& $di run --draft -t '.\验证记录.docx' -s '.\扫描规范.pdf' -s '.\测试数据.xlsx' --task '按批注填写，实测数值取范围'
```

路径明确时，这一条命令从建任务一直做到草稿、来源快照和审核报告。遇到来源不明、缺件或 OCR 原页待核，就在本次输出里列出问题；在同一任务里记录回答后继续。只想先看方案时，使用 `run`。项目目录名含空格或中文时保留引号。

| 你要做什么 | 命令示例 |
|---|---|
| 查看环境、转换后端和 OCR 能力 | `& $di doctor` |
| 查找原文并读回一条引用 | `& $di search '任务目录' '电压'`，再执行 `& $di show '任务目录' 'S1:P3' --full` |
| 查看待确认项、记录你的选择 | `& $di questions '任务目录'`。若你实际回答“Q1=2”，可执行 `& $di answer '任务目录' Q1=2 --user-quote 'Q1=2'`。其他回答沿用各自原话与选择。 |
| 生成草稿并读取审核意见 | `& $di draft '任务目录'`、`& $di review '任务目录'` |
| 你确认后生成终稿 | `& $di final '任务目录'`。有本地转换后端时可按需加 `--format pdf` |
| 检查一个已有的 DOCX/XLSX 文件 | `& $di doctor --selfcheck '成品.docx'` |

原文件保持只读。默认在发起任务时的当前工作目录下生成 `整合输出\<任务名>\`，其中包含 `草稿\`、`审核报告.md`，定稿后还有 `终稿\`。草稿批注中的链接指向来源快照，移动草稿时应保留相邻的快照目录。待确认项按任务保存；源文件换版后，已绑定原版本的回答需要重新核对。

## Windows 合并验收包结构

```text
traced-template-fill/
  SKILL.md            Agent 的调用条件、执行入口和文档审核流程
  README.md           本手册
  run.cmd             Windows 原生入口，校验、自动部署并运行
  run.ps1             PowerShell 入口，复用相同环境
  run.sh              Windows Git Bash 入口
  install.ps1         安装与自检，由 run.ps1 按需调用
  payload.sha256      载荷校验值及版本识别依据
  payload.zip         真正的离线载荷
    traced-template-fill/
      runtime-bom.cdx.json   对应平台的 CycloneDX 组件清单
      runtime/python/   Windows x64 Python、标准库、许可证
      runtime/ocr/      Tesseract 命令行程序（含 Leptonica）
      runtime/tessdata/ 简体中文、英文模型及来源记录
      vendor/           PDF 依赖、版本、哈希及许可证
      scripts/          文档整合、OCR 和离线自检脚本
      config/profiles/  排版配置
      config/rules/     内置字段别名与规则默认值
  references/          命令参考、规则及示例
```

## 自行调整技能能力

先确定要改哪一层。多数调整不需要改技能文件，也不需要重新构建。

| 想调整的内容 | 改哪里 | 需要重建吗 |
|---|---|---|
| 某个产品的标签别名、段序、工况名、列类型、极性、单参数精度 | 任务级规则文件：`run`/`new` 加 `--test-rules 规则.json`，批量用 `batch new --test-rules` | 不需要 |
| 让以后的任务把某个数据对应作为推荐项 | `answer 任务 Q4=2 --remember --user-quote "用户原话"`，写入项目 `.doc-integrator/learned.json` | 不需要 |
| 摘抄的字体、字号、行距、图表编号 | `DI profile --text "正文仿宋三号……" --save 公文`，任务中加 `--profile 公文` | 不需要 |
| 默认别名表和测试规则、识别词表、提问与判断规则、Agent 操作步骤 | 技能源码：`config/rules/*.json`、`scripts/dilib/*.py`、`SKILL.md`、`references/` | 需要 |

### 不改技能文件的调整

规则文件只能使用下列字段，写错字段名会被拒绝。示例：

~~~json
{
  "product": "VX8551",
  "program_version": "B217",
  "aliases": {"IDD": {"symbol": "ICC", "evidence": "VX8551 测试程序 B217 别名表"}},
  "segment_order": {"TUP_TDN_AUX": ["TUP", "TDN"]},
  "condition_names": {"Vnorm": ["中间电压", "标称电压"]},
  "column_types": {"VREF": "measurement"},
  "polarity": {"VOS": "signed"},
  "symbol_formats": {"VREF": {"decimals": 4}}
}
~~~

- `aliases` 每项必须写 `symbol` 和 `evidence`（依据出处）。`segment_order` 的键是去掉条件后缀的标签。`column_types` 取 `measurement` 或 `judgment`，`polarity` 取 `signed` 或 `absolute`。
- 规则文件在建任务时复制进任务。之后改文件不影响已建任务；需要生效时重新建任务。规则变化后，已登记的回答会按新规则重新核对。
- `--remember` 只记数据对应类回答，以后只作推荐项，每次仍要确认。项目规则在 `.doc-integrator/`，不随技能升级覆盖。

### 修改技能本身

1. **在源码副本上改。** 取得与当前部署同版本的仓库，在副本里修改。不要直接改项目里已安装的技能目录：配对运行时在首次部署时按 SHA-256 复制了一份技能文件（`runtime/skill-files.json`），实际执行的是那份副本，直接修改不会生效；重新部署时还会报 “Skill differs from the approved runtime pair”。
2. **常见修改位置。**
   - 默认别名：`traced-template-fill/config/rules/aliases.json`，键是测试标签中的词，值是记录中的参数符号。
   - 默认测试规则：`config/rules/test-data.json`，含条件后缀、条件名称、修约方式等。修改后把其中的 `version` 加一。
   - 识别文件类型的词：`scripts/dilib/planner.py` 的 `DOC_WORDS`，例如“规程”“技术条件”。
   - 照抄委托原话时哪些说法算答复：`scripts/dilib/decisions.py` 顶部的 `SEGMENT_TOPIC`、`UNIT_FINDING`、`CONDITION_FINDING` 等。建议答案的识别规则在 `scripts/dilib/suggestions.py`。
   - Agent 的操作步骤和返回值处理：`SKILL.md`，详细说明在 `references/`。
   - 新增 Python 文件时，同时登记到 `tools/skill-files.txt`，否则构建会失败。
3. **自测。** 在仓库根目录运行 `python -B qa/run_tests.py`。再生成盲测题并与改前版本对比：

   ~~~sh
   python qa/blind_variants.py generate 题目 答案 --seed 20261128 --cases 2
   python qa/replay_case.py 题目 答案 --tree ../改前仓库 --tree . --out 复验结果.json
   ~~~

   结果列出每道题的提交次数、退回次数、首轮问题和判分；错填必须为 0。有 Claude Code 环境时再用 `qa/run_blind_variants.py` 跑真实模型。
4. **改版本号。** 同时修改 `SKILL.md` 的 `metadata.version` 和 `scripts/dilib/__init__.py` 的 `__version__`，例如 `1.4.1-本单位.1`，并在 CHANGELOG 最上方用同一版本号记录改动。仓库根目录运行 `python -B tools/ci/check_version.py` 可核对三处是否一致。
5. **安装。**
   - 只需要源码能力且目标机有 Python 3.10+ 时，用同版源码包和安装器加 SourceOnly 参数。安装器会备份旧技能和原运行时入口，确保项目调用当前源码。PDF 文字提取需要另备相应 Python 依赖。
   - 需要 OCR 等完整运行时：按仓库 README“源码、精简包和离线套装”一节，用同一个版本号重新构建技能 ZIP、平台运行时和安装脚本，再用 `install.cmd`、`install.ps1` 或 `install.sh` 安装。新运行时会登记修改后技能文件的摘要。
6. **回退。** 安装器把旧版整目录备份在 `.traced-template-fill/backups/<时间与编号>/`。源码方式请自行保留旧目录。把备份目录放回原位置，重新开启会话即可。用 git 管理时，`git revert` 对应提交后重新构建。
7. **评审。** 自定义版本是新的软件包，按单位要求重新做安全评审和 Tier 1 门禁，记录改动人和改动原因。

## 常见问题

| 现象 | 处理 |
|---|---|
| 换电脑后是否要重新部署 | 将与目标系统和 CPU 匹配的完整套装拷到新机器。首次任务会校验载荷并用内置样文实测中英文 OCR。以后复用同版环境。保留解压的载荷，启动器发现必需脚本缺失或为空时会用它修复。 |
| 首次验收通过，任务中扫描页仍然没有文字 | 首次验收验证套装自带的 OCR；业务命令沿用用户设置。检查 `DI_OCR`、`DI_NO_VENDOR` 和 `DI_CACHE_DIR`，再结合审核报告中的页码核对。 |
| Word 报“无法创建工作文件” | 转换器为本次任务创建可写的临时目录。当前账户能够创建缺失的 Word 缓存时会自动补建。Word 2010 读取符合条件的本地普通旧版 Word 文档时，优先用已安装的 Microsoft Wordconv 转为 DOCX 并校验结果，避开已复现的 Word 后台长时间无响应。配置了文件阻止策略或带受限来源标记的文件交由 Office 处理。系统拒绝写入 `Content.Word` 时，错误信息会列出相应路径。仍不可用时继续尝试本机可用的其他办公后端。DOC、PDF 导出需要支持相应格式的可用后端；错误信息会指出失败原因。 |
| 更新了项目里的 skill，Claude 仍用旧版 | 核对本次加载的 `SKILL.md` 路径。个人和项目目录各有一份 `traced-template-fill` 时，保留所需的 `rules/`、`profiles/`，把旧数据迁到项目的 `.doc-integrator/`，将停用副本移到技能发现目录外备份，再打开新会话。 |
| 新机器提示找不到 python 或 pip | 用套装根目录的 `run.ps1` 运行。它会选择内置解释器。核对拿到的是带 `payload.zip` 的自部署版。 |
| 扫描页未识别，或者单位、数值看起来不对 | 运行 `doctor`，确认中英文模型可用，检查当前会话是否设置了 `DI_OCR=off`。打开审核报告列出的原页；必要时提供更清晰的扫描件或原始电子表格。 |
| 只有旧版文件时提示转换失败 | 用 `doctor` 检查本机后端；在本机办公软件中尝试打开原件，或请提供方另存为 DOCX/XLSX。 |
| Windows 旧版 Office 遇到超长路径 | 技能默认在独立短路径中转换，成功后写回指定位置。可运行 `doctor` 核对暂存根目录与后端预算。出现交付路径提示时，可在新任务显式指定较短的 `--out`。已生成的草稿如需通过旧版 Word 打开，请将草稿和旁边的 `源文件快照` 一起复制到短目录，保留相对位置。受保护的来件请在 Office 中打开确认后另存。 |
| 校验失败或载荷不完整 | 从可信交付位置重新复制完整 ZIP 并核对整包 SHA256。保留原有可用版本，完整复制后再重试。 |
| 安装目录不可写、策略禁止脚本 | 使用当前用户可写的项目及用户目录，并按内网管理流程允许执行相应脚本。 |
| 模型不能在内网访问，或 Agent 没有命令权限 | 请管理员提供内网可用的 Agent/模型及执行权限。也可按上方 PowerShell 示例直接操作技能。 |
| 默认草稿生成了，终稿仍被拦截 | 查看 `终稿拦截清单.md`。正式回答数据来源、OCR 核对和默认值问题；正式选择与草稿不同的，先重新出草稿。 |

## 已验证的环境

Windows x64 上使用包内 CPython 3.14.10 跑过简体中文与英文扫描页、带原生文字的 PDF 和混排页。使用外网代理不可用的测试环境与本机 Word 2010、Excel 2010，已验证 DOCX → DOC → DOCX、XLSX → XLS → XLSX 及两种 Office 文件导出 PDF；转换后能读回原文和数值。还验证了从样例模板生成草稿、读取 Word 人工批注与正文修改，再交付 DOCX、DOC、PDF 和 Markdown。另在 Windows 本地隔离运行的 LibreOffice 26.8.3.1 上验证了草稿审核、DOCX → DOC → DOCX 和 PDF 导出。往返文件的生成器和 PDF 的 Producer 均已核实，两个批注保留。其他 Office 版本、WPS 和本单位模板需分别实测。


## 工作区、数据与清理

在工作目录启动 Agent。输入可以是本机任意可读路径，文件名不唯一时，助手列出候选路径，等待选择。默认 `find` 只查工作区，指定 `--dir` 时只查所列目录。产物在当前目录的 `整合输出/<任务>/`，可以用 `--out` 指定输出根目录。

模板和来源原件保持只读。任务草稿旁的 `源文件快照/` 包含可供批注链接访问的来源副本；任务目录、原话记录和审核报告均可能含敏感信息。共享的 `整合输出/_缓存/` 包含解析文本、提取媒体和旧格式转换件。本地解析与 OCR 无需联网。Agent 能看到工具返回的文字，`show --full` 会把选中引用的完整内容交给宿主模型。使用外部模型时，这些内容会随对话发送给对应服务；内网保密任务请使用获准的模型环境。

关闭正在使用该输出目录的任务后，运行 `DI clean` 预览可清理的解析缓存，确认后运行 `DI clean --apply`。自定义输出根使用 `--out <输出根>`。草稿、快照、原件、终稿和审核记录继续保留。删除原件前务必考虑后续审核与历史任务的需要。

项目长期规则保存在工作区的 `.doc-integrator/learned.json`，排版规范在同目录下的 `profiles/`。跨项目只读默认值可放在 `DI_USER_DATA_DIR` 指定目录下的同名文件。老版本的定制规则可按项目迁入；同键优先使用项目设置。重新打开旧任务时可直接使用原任务目录。

在限制写用户目录的沙箱中，把 `DI_CACHE_DIR` 设为项目内可写的绝对目录再运行启动器。Windows 使用 `$env:DI_CACHE_DIR = Join-Path $PWD '.doc-integrator/runtime-cache'`；Linux 使用 `export DI_CACHE_DIR="$PWD/.doc-integrator/runtime-cache"`。每次任务使用同一位置。应用控制拒绝启动解释器或原生库时，按单位流程核准该版本。

定稿时，已有模板批注用 `--template-comments keep|drop` 选定去留，审核人批注用 `--reviewer-comments keep|drop` 单独选择。两类都存在时，可以一次说明两项决定。来源、样品对应和四个影响草稿、终稿或长期规则的选项用 `--user-quote "用户原话"` 随命令登记。

## 在内网交给 Agent 操作

启动会话前进入本次项目目录，把模板与来源的完整路径交给 Agent。首次运行会在用户目录部署 Python、PDF 库及中英文 OCR。可用 `DI_RUNTIME_DIR` 指定存放不同版本运行时的目录，例如 `$env:DI_RUNTIME_DIR = Join-Path $PWD '.doc-integrator/runtime'` 或 `export DI_RUNTIME_DIR="$PWD/.doc-integrator/runtime"`。它优先于原有 `DI_CACHE_DIR` 的安装位置。安装成功后，同一版本直接复用。

用套装启动器运行 `doctor --prune` 可预览旧版本，运行 `doctor --prune --apply` 才执行清理。当前版、最近安装的其他可验证版本、使用中的版本及改过规则、配置或其他文件的版本会保留。旧套装未登记安装时文件状态，也会保留。Linux 上若挂载为 `noexec`，可将 `DI_RUNTIME_DIR` 或 `XDG_DATA_HOME` 指向允许执行的文件系统后重新启动。

使用 `run --draft --json` 建立任务。若有待答题，Agent 直接展示返回的问题。回答后用 `answer --draft --json` 一步继续。多项核对可经 `questions --csv` 导出和 `answer --from-sheet` 回填；测试程序清单支持 XLSX 和 CSV。用 `answer --evidence` 提交时，技能会核对来源、段序和单位，登记文件摘要及实际工况。操作格式见技能中的 `references/commands.md`。

文件解析、OCR、缓存、草稿及来源快照均在本机处理。Agent 调用 `show --full`、展示问题或向模型转述时，当前片段会进入其配置的模型服务。机密数据应使用已获准的内网模型端点。缓存清理预览使用 `clean`，确认清理用 `clean --apply`；草稿、来源快照和审核事实仍保存在任务目录，可按项目留存要求单独管理。

同批次有多份独立任务时可用 `batch draft 清单.json --jobs 2`；旧缓存的空间检查用 `doctor --prune` 预览。Linux 若提示文件系统以 noexec 挂载，请把 `DI_RUNTIME_DIR` 指到允许当前用户执行文件的位置。
