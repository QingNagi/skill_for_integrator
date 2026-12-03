# STM32 选型对比例子

这个例子演示如何从三份数据手册核对具体型号的参数，把出处写进 Word 草稿的批注，再经过人工审核出终稿。

1. 安装技能后，打开一个练习项目。把 Word 模板、三份 PDF 和任务说明交给 Agent。 [Word 模板](STM32选型对比模板.docx) · [三份 PDF](sources/) · [任务说明](任务.txt)
2. 对 Agent 说“请按任务说明填写 STM32 对比模板，先给我带来源批注的草稿、审核报告和来源副本。” 等 Agent 返回路径后，打开草稿的批注，按给出的页码核对数据手册。自动匹配不了的参数可以核对原文后补录。 [手工补录说明](../../../../traced-template-fill/references/manual-operations.md)
3. 核对通过后，告诉 Agent 需要哪个终稿格式。运行时会新建自己的任务目录，实际路径以 Agent 返回的结果为准。 [找草稿和终稿](../../guide.md#4-去哪里取文件)

原来一次实跑的结果可供对照。 [运行截图](../../../../docs/images/06-复杂示例-STM32选型.png) · [当时的审核记录](../../../../docs/examples/STM32选型参数对比_审核报告.md) · [Word 终稿](../../../../docs/examples/STM32选型参数对比_终稿.docx) · [PDF 终稿](../../../../docs/examples/STM32选型参数对比_终稿.pdf) · [Markdown 终稿](../../../../docs/examples/STM32选型参数对比_终稿.md)
