# 溯源填写助手（traced-template-fill）

把规范、任务书或测试数据填入已有的 Word 模板，交付带来源批注的草稿、来源快照和审核报告。审核人确认后才生成终稿。旧名为 `doc-integrator`。

第一次使用时，把对应平台的一个完整离线包交给项目里的 Agent。手册提供可复制的话术、随包练习和实际生成文件的截图。[零基础使用手册](tools/offline/guide.md) · [交付文件规范](traced-template-fill/references/delivery.md)

## 内网首次使用

Windows x64、Linux x86_64 和 Linux aarch64 各有独立的运行时套装，均使用同一份技能指令。离线套装包括 Python、PDF 后端和中英文 OCR；旧版 Word/Excel 文档转换与 PDF 导出使用目标机已有的办公软件。

**Windows x64 可以直接用 GitHub 的分支 ZIP 安装。** 在 1.4.6 交付分支选择 `Code → Download ZIP`，全部解压，打开 `deploy` 文件夹，双击 `install-claude-code.cmd`。更新后的分支 ZIP 自带经校验的运行时，安装无需联网或预先安装 Python。默认给当前 Windows 用户安装，并登记到 Codex 和 Claude Code。安装完成后重新打开项目会话。[一键安装说明](安装说明.md)

Linux 请使用与架构匹配的完整离线包，或在已装 Python 3.10+ 的机器上运行 `deploy/install-claude-code.sh`。[版本记录](CHANGELOG.md) · [内网使用手册](tools/offline/README.md) · [1.4.1 验收记录](qa/reports/1.4.1.md)

Windows x64 的分支 ZIP 可以原样交给能执行本地命令的内网 Agent，按包内说明安装到当前项目。[复制给 Agent 的一句话](安装说明.md#给-agent-的一句话安装)

也可把对应平台的完整 ZIP 或 tar.gz 交给 Agent。包内的 `SKILL.md` 和 `README.md` 说明如何配置到当前宿主并运行自检。已有 Python 3.10+ 且只需 DOCX/XLSX 和文本时，可以单独传源码 ZIP。[平台完整包操作步骤](tools/offline/README.md#收到一个技能附件时)

## 源码安装与调用

维护者可以直接运行仓库内的 [traced-template-fill](traced-template-fill)。正式安装时，将同版技能 ZIP、平台运行时、安装脚本、deploy.py 及 SHA256SUMS 清单放在同一目录并核验摘要。Windows 运行 `.\install.ps1 -ProjectRoot <项目>`，也可在 cmd 或资源管理器里用 `install.cmd -ProjectRoot <项目>`；Linux 运行 `sh install.sh --project-root <项目>`。安装器备份选定范围内的旧副本，在两个宿主间共享同一份技能，并从实际入口运行 `doctor`。[安装与迁移](tools/offline/README.md)

| 使用环境 | 项目内位置 | 调用示例 |
|---|---|---|
| Claude Code | `.claude/skills/traced-template-fill/SKILL.md` | `/traced-template-fill 按报告里的批注摘入任务书的进度要求，先出草稿` |
| Codex | `.agents/skills/traced-template-fill/SKILL.md` | `$traced-template-fill 把规范和测试表填进这份验证记录` |

需要调整别名、段序、排版或提问规则时，先看[自行调整技能能力](tools/offline/README.md#自行调整技能能力)：多数调整不必改技能文件。需要用户级安装时，改用 `-User` 或 `--user`。项目级安装会打印检测到的全局条目位置。技能支持自然语言触发。没有技能加载器时，可在技能目录直接执行 `python scripts/di.py --help`。[命令参考](traced-template-fill/references/commands.md)

## 提交一个任务

批量任务可以让 Agent 直接出草稿，也可以指定“交接后由我亲自出稿”。交接模式先收齐答案，封存输入与决定。审核人结束规划对话后，在独立终端启动本批的“出稿”脚本，逐项确认并领取交付清单。[内网操作步骤](tools/offline/README.md#由审核人启动批量出稿)

给出**目标模板、来源文件和取值要求**。例如，“把规范里的电特性填进验证记录，再从测试表取每个样品的中间电压结果。同一样品有多个值时填最小值到最大值，用 ~ 连接。” 指定批次、型号或版本能帮助核对来源。多份记录可按文件名配对，再检查批量清单。[完整示例](traced-template-fill/references/examples.md)

纯源码使用下表选择 Python。

| Python 环境 | 可用能力 |
|---|---|
| 3.10 及以上 | DOCX、XLSX、文本处理。 lite 包随附 pypdf，支持 PDF 文本层；源码安装时需自备兼容的依赖 |
| 自行配置完整 PDF 后端 | 解释器须满足所选 pdfplumber、pdfminer.six、pypdfium2、Pillow 等各自的版本和架构要求，另需 Tesseract 以及中英文模型 |
| 三平台完整离线套装 | 自带 CPython 3.14.10 及中英文 OCR |

在技能目录运行 `python scripts/di.py doctor` 可查看本地 Office 转换能力和 PDF 后端。DOCX/XLSX 与文本输入可离线处理。旧 Word 文件转换、DOC/PDF 导出需要本机安装可用的 Office、WPS 或 LibreOffice；没有转换软件时可以直接提供 DOCX/XLSX。平台离线包、精简包、Python 兼容性及许可见 [依赖说明](traced-template-fill/vendor/README.md)。

## 审核与定稿

1. 任务记录在发起任务时当前工作目录下的 `整合输出/<任务>/`；草稿和终稿默认另外交付到模板所在目录（`<模板名>_草稿.docx`、`<模板名>_终稿.docx` 和 `源文件快照/`），默认只交付 DOCX。用户要求 PDF/Markdown/Excel 或与 `.doc` 模板同格式时，`final --format pdf/md/xlsx/original` 只交付这些格式，任务目录保留 DOCX 主稿。在交付草稿上审核，保留旁边的 `源文件快照/`，以便从批注跳回对应章节、表格或样品数据。使用新的 Word/WPS/LibreOffice 环境时，先试点一处批注。打开任务目录的 `审核报告.md` 查看哪些值已核对、哪些位置未填。
2. 查看带 ⚠ 的批注。模板里的旧值、本批未核的来源、仅按标题匹配的章节和未读取页都值得复核。0/1 通过标志不能代替实测值。若数据文件缺少型号或批号，或两个文件的样品编号完全不对应，请核对文件或明确对应关系。按推荐出草稿后，定稿前仍须正式回答遗留问题。
3. 可以直接修改草稿，也可以加批注意见。保存并关闭后告诉助手“按批注修改”或“确认定稿”。重新生成时会尝试带入上一版的直接修改和批注。可定位的冲突保留人工修改，并在批注内给出新规划值。旧版保留，无法合并的内容需对照核实。
4. 在任务的 `decisions.jsonl` 保存审核原话。关键决定的严格定稿接受审核人直接在 Word 回复或亲自在交互终端运行 `confirm`。任务内 `终稿/` 保留 DOCX 主稿，交付路径和配套图片以当次结果为准。模板批注和审核人批注可分别选择保留或删除。交付缺件时，结果会列出已成功生成的文件及未完成的项目。[交付文件规范](traced-template-fill/references/delivery.md)

如果终稿检查发现未核值、占位文字、本机路径、结构错误等问题，助手会给出 `终稿拦截清单.md`。逐项处理后再定稿。只有你明确接受具体遗留项时，助手才可带着这些问题定稿，并留存内部记录 `终稿遗留项.md`。请结合脚本对作者信息、保留批注、外部链接等的提示决定是否外发。

## 格式和范围

- 目标为 DOCX 或可转换为 DOCX 的 Word 模板。Excel 是可读取的数据源；命令行无法生成已填写的 Excel 工作簿。
- PDF 文字和表格由 pdfplumber 读取。PDFium 渲染扫描页或混排页中的图片区域，交给本地 Tesseract 识别简体中文和英文。识别文字保留原页引用，低置信度的数字会提示复核。合并表头、手写数字和单位请对照原页检查。仅有 pypdf 时可读取文本层。Word 内嵌图片及独立图像可先转成逐页 PDF，再交给技能处理。
- 默认摘抄规范采用标题黑体三号、正文宋体小四、首行缩进两字、1.5 倍行距，并给图表编号。填写记录时沿用现有单元格格式。指定新排版要求可用 `profile` 保存并在任务中选用。[排版与命令](traced-template-fill/references/commands.md)

## 源码、精简包和离线套装

仓库提供源代码，1.4.6 交付分支还附带 Windows x64 运行时。直接安装 `traced-template-fill/` 即可处理已有的 DOCX/XLSX，PDF 读取和扫描件识别使用平台运行时或部署方已装的兼容后端。维护者可在本地构建并分别评审以下产物。

| 产物 | 内容 | 使用位置 |
|---|---|---|
| source ZIP | 可独立安装的技能，不含 wheel 或解释器 | 用于技能本体复核 |
| 精简依赖 ZIP | 两个纯 Python wheel、固定版本、哈希与许可证 | 与技能 ZIP 搭配；已有 Python 3.10+，仅需 PDF 文本层 |
| 平台运行时 | 此架构的 Python、PDF 原生库、中文和英文 OCR、校验清单与许可 | 与同一构建的技能 ZIP 配套，安装在用户数据目录 |
| 完整离线套装 | 技能、对应架构 Python、PDF 原生组件、中英文 OCR 模型及许可证 | 本机或内网项目配置与验收。项目许可与发布审批待定 |

以下命令从仓库根目录运行，输出到仓库外的 `../release/`。依赖下载仅在构建机进行。校验、构建阶段可以从 `--vendor-dir` 或 `--from-dir` 指定的本地目录取原件。

```powershell
python tools/fetch_vendor.py --platform all --mirror pypi
python tools/build_offline_bundle.py --platform source,lite --tag review --out ../release
python -m venv .build/zig
& ./.build/zig/Scripts/python.exe -m pip install ziglang==0.14.1 Pillow==13.0.0
$zig = & ./.build/zig/Scripts/python.exe -c "from pathlib import Path; import ziglang; print(Path(ziglang.__file__).with_name('zig.exe'))"
foreach ($platform in 'win_amd64','manylinux_x86_64','manylinux_aarch64') {
    & ./.build/zig/Scripts/python.exe tools/build_ocr_runtime.py --zig $zig --platform $platform
    if ($LASTEXITCODE) { throw "OCR 构建失败 ($platform)" }
}
python tools/build_win64_agent_kit.py --runtime-only --out ../release/traced-template-fill-runtime-win64.zip
python tools/build_win64_agent_kit.py --out ../release/traced-template-fill-offline-win64.zip
python tools/build_linux_agent_kit.py --arch all --fetch-inputs --from-dir ../build-inputs --out ../release
python tools/build_linux_agent_kit.py --arch all --runtime-only --from-dir ../build-inputs --out ../release
```

以上是 Windows 构建机的三平台交叉编译示例。正式安装使用交付目录中的 install.ps1 或 install.sh，在选定项目配置宿主入口和用户数据目录内的运行时。已备齐原件、Tesseract 和 wheel 后，可离线执行 `python -B tools/build_offline_bundle.py --platform release --tag 1.4.6 --from-dir ../build-inputs --out ../release`，一次生成八件、Windows 与 Linux 安装入口、共用安装程序及摘要清单。[构建输入、原件摘要与工具链](traced-template-fill/vendor/README.md)

同一份 Markdown 手册随完整包交付。对独立技能 ZIP 运行官方 Tier 1。依赖和运行时另外核对原件、许可、SBOM、漏洞记录及解包后的病毒扫描。部署方可通过可信渠道取得摘要或签名，用 SHA-256 核对收到的字节。[第三方组件和许可](traced-template-fill/THIRD_PARTY_NOTICES.md) · [评审入口与证据](qa/README.md)

## 数据流

文档解析、OCR、草稿和来源快照留在本机。Agent 展示的原文、问题和工具输出会进入它配置的模型会话，涉及内网数据时应使用获准的内网端点。使用手册给出了缓存和任务证据的保留范围。[内网使用手册](tools/offline/README.md)
