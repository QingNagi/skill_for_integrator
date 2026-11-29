# 1.4.3 语义与代理评测

在 GitHub Actions 手动运行 **Skill source Tier 2** 或 **Skill source Tier 3**。两项使用同一个 Actions secret `NVIDIA_API_KEY`，仅评测步骤可读取该变量。工作流使用 NVIDIA SkillEvaluator 1.2.1。报告由工作流上传，保留每次运行的证据。[SkillEvaluator 1.2.1](https://pypi.org/project/skillevaluator/1.2.1/)

Tier 2 检查技能说明和引用文档的内部重叠，再与 `tier2/` 中两份合成的相邻技能说明比对。使用 NVIDIA Build 的 `nvidia/nemotron-3.5-embed-1b` 嵌入模型。比较目录覆盖办公格式转换和实测数据核查。[Tier 2 指南](https://docs.nvidia.com/skills/skillevaluator/tier2-deduplication)

Tier 2 从与源码门禁相同的技能包解包，并恢复 Linux 启动脚本的执行权限。Tier 3 先复制这份技能包的文件，再加入评测专用的 `evals/`。评估器把执行权限和加入的评测用例都计入目标摘要。对外发布资格要求同一评测目标的报告时，应在同一份临时评测目录上运行三个 Tier，并保留相同的目标摘要。

Tier 3 在 Docker 中运行 Claude Code，每个用例分别有加载技能和基线两组。NVIDIA Build 提供模型服务。`evals.json` 定义 10 个正例和 1 个无需文件操作的负例。`prepare.py` 使用 `qa/accuracy_suite.py` 生成合成 Word、Excel 和采集说明，另有两例置于多层中文目录，测量表单名为 254 UTF-8 字节。评测配置和逐格答案仅在临时技能副本中生成。[官方数据集契约](https://docs.nvidia.com/skills/skillevaluator/eval-datasets)

两组共用 `environment/Dockerfile`，其中包含 Claude 检查来件类型时可用的 `file` 工具和系统 CA 证书。

评分保留 SkillEvaluator 的五个维度。自定义评分另记实测值逐格正确率、应填值正确率和应留空正确率。负例由官方评测检查聊天答复，由自定义评分检查交付目录。工作流按官方 Tier 3 判定控制退出码，上传公开报告作为证据。[官方报告契约](https://docs.nvidia.com/skills/skillevaluator/reports)

工作流通过评测进程的 `SKILL_EVAL_GOAL_ACCURACY_BUDGET=24000` 保留足够的近期工具输出，包括草稿生成回执和 Word 回读。两组使用同一证据长度和评分标准。模型评分与逐格评分使用同一份封存答案，答题模型只收到任务要求和来件。工作流从原始运行目录读取评测器组装的正式报告数据，再检查裁定和证据完整性。

在 Linux 上从仓库根目录验证数据集和评分器，无需模型凭据。

```bash
python -m pip install 'skillevaluator[tier3]==1.2.1' 'python-docx==1.2.0' 'openpyxl==3.1.5'
python -B evals/test_grader.py
scratch=$(mktemp -d)
python -B evals/prepare.py "$scratch/traced-template-fill"
skillevaluator tier3 validate "$scratch/traced-template-fill" --strict --harbor-contract
```
