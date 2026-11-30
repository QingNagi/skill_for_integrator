import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ops = []

def link(alias, label, ref):
    return {"label": label, "alias": alias, "ref": ref}

def put(cell, value, comment, links):
    ops.append({"op": "set_text", "cell": cell, "text": value})
    ops.append({"op": "comment", "anchor": cell, "text": comment, "links": links})

rows = [
    (1,
     ["Arm Cortex-M3；72 MHz", "Arm Cortex-M4 + FPU；168 MHz", "Arm Cortex-M0；48 MHz"],
     [("S1", "PDF 第1页 Features；第10页 Table 2 CPU frequency", [link("S1", "第1页", "page1"), link("S1", "Table 2", "T3.R12")]),
      ("S2", "PDF 第1页 Features；第14页 Table 2 Maximum CPU frequency", [link("S2", "第1页", "page1"), link("S2", "Table 2", "T4.R13")]),
      ("S3", "PDF 第1页 Features；第10页 Table 2 Max. CPU frequency", [link("S3", "第1页", "page1"), link("S3", "Table 2", "T1.R11")])]),
    (2,
     ["64 KB Flash / 20 KB SRAM", "512 KB Flash / 192 KB 系统 SRAM + 4 KB 备份 SRAM", "16 KB Flash / 4 KB SRAM"],
     [("S1", "PDF 第10页 Table 2，STM32F103Cx 的 64 KB 档；SRAM 20 KB", [link("S1", "Flash", "T3.R1"), link("S1", "SRAM", "T3.R2")]),
      ("S2", "PDF 第13页 Table 2，STM32F407Vx 的 512 KB 档；系统 192 KB + 备份 4 KB", [link("S2", "Flash", "T3.R1"), link("S2", "SRAM", "T3.R2")]),
      ("S3", "PDF 第10页 Table 2，STM32F030F4 列", [link("S3", "Flash", "T1.R1"), link("S3", "SRAM", "T1.R2")])]),
    (3,
     ["LQFP48；48 引脚（C=48，T=LQFP）", "LQFP100；100 引脚（Vx）", "TSSOP20；20 引脚（F=20，P=TSSOP）"],
     [("S1", "PDF 第10页 Table 2；第107页订货信息：C=48 引脚，T=LQFP", [link("S1", "封装表", "T3.R15"), link("S1", "订货信息", "H118")]),
      ("S2", "PDF 第14页 Table 2，STM32F407Vx 对应 LQFP100", [link("S2", "封装表", "T4.R17")]),
      ("S3", "PDF 第10页 Table 2；第88页订货信息：F=20 引脚，P=TSSOP", [link("S3", "封装表", "T1.R14"), link("S3", "订货信息", "H132")])]),
    (4,
     ["37 GPIO", "82 GPIO", "15 GPIO"],
     [("S1", "PDF 第10页 Table 2，STM32F103Cx 列", [link("S1", "GPIO 行", "T3.R10")]),
      ("S2", "PDF 第14页 Table 2，STM32F407Vx 列", [link("S2", "GPIO 行", "T4.R9")]),
      ("S3", "PDF 第10页 Table 2，STM32F030F4 列", [link("S3", "GPIO 行", "T1.R10")])]),
    (5,
     ["3 个通用 16 位 + 1 个高级控制定时器；另有 SysTick", "10 个通用 + 2 个高级 + 2 个基本定时器；另有 SysTick", "4 个通用 16 位 + 1 个高级控制；无基本定时器；另有 SysTick"],
     [("S1", "PDF 第1页 Seven timers；第10页 Table 2", [link("S1", "第1页", "page1"), link("S1", "定时器表", "T3.R3")]),
      ("S2", "PDF 第13页 Table 2：通用/高级/基本定时器数量", [link("S2", "定时器表", "T3.R6")]),
      ("S3", "PDF 第10页 Table 2，F4 列及脚注：TIM15 不存在", [link("S3", "定时器表", "T1.R3"), link("S3", "脚注", "P202")])]),
    (6,
     ["7 通道 DMA；独立 + 窗口看门狗；RTC", "16 流 DMA；IWDG + WWDG；RTC", "5 通道 DMA；独立 + 系统看门狗；RTC"],
     [("S1", "PDF 第1页 DMA、watchdog 与 RTC/32 kHz 描述", [link("S1", "第1页", "page1")]),
      ("S2", "PDF 第1页 General-purpose DMA；第13页 Table 2 IWDG/WWDG/RTC", [link("S2", "第1页", "page1"), link("S2", "Table 2", "T3.R9")]),
      ("S3", "PDF 第1页 DMA、watchdog 与 RTC 描述", [link("S3", "第1页", "page1")])]),
    (7,
     ["SWD + JTAG", "SWD + JTAG + Cortex-M4 ETM", "SWD"],
     [("S1", "PDF 第1页 Debug mode", [link("S1", "第1页", "page1")]),
      ("S2", "PDF 第1页 Debug mode", [link("S2", "第1页", "page1")]),
      ("S3", "PDF 第1页 Serial wire debug", [link("S3", "第1页", "page1")])]),
    (8,
     ["2 × 12 位 ADC；10 通道（Cx）", "3 × 12 位 ADC；16 通道（Vx）", "1 × 12 位 ADC；9 外部 + 2 内部通道"],
     [("S1", "PDF 第10页 Table 2，Cx 列为 2 个 ADC、10 通道", [link("S1", "ADC 表", "T3.R11")]),
      ("S2", "PDF 第14页 Table 2，Vx 列为 3 个 ADC、16 通道", [link("S2", "ADC 表", "T4.R10")]),
      ("S3", "PDF 第10页 Table 2，F4 列为 9 外部 + 2 内部通道", [link("S3", "ADC 表", "T1.R9")])]),
    (9,
     ["1 µs（原文为转换时间）", "2.4 MSPS；三重交错模式 7.2 MSPS", "1.0 µs（原文为转换时间）"],
     [("S1", "PDF 第1页：2×12-bit、1 µs A/D converters", [link("S1", "第1页", "page1")]),
      ("S2", "PDF 第1页：3×12-bit、2.4 MSPS；triple interleaved 7.2 MSPS", [link("S2", "第1页", "page1")]),
      ("S3", "PDF 第1页：one 12-bit、1.0 µs ADC", [link("S3", "第1页", "page1")])]),
    (10,
     ["温度传感器；比较器/DAC：已核对页未列出", "2 × 12 位 DAC；温度传感器；比较器未列出", "温度传感器（ADC_IN16）；比较器/DAC：已核对页未列出"],
     [("S1", "PDF 第1页 ADC 项明确列出 Temperature sensor；未列出不等于所有资料证明不存在", [link("S1", "第1页", "page1")]),
      ("S2", "PDF 第1页明确列出 2×12-bit D/A converters；第18页框图含温度传感器", [link("S2", "第1页", "page1"), link("S2", "框图", "H49")]),
      ("S3", "PDF 第17页 3.10.1：温度传感器内部连接 ADC_IN16", [link("S3", "温度传感器", "H36")])]),
    (11,
     ["3 × USART", "4 × USART + 2 × UART", "1 × USART（USART2～USART6 不存在）"],
     [("S1", "PDF 第10页 Table 2，Cx 列", [link("S1", "USART 表", "T3.R7")]),
      ("S2", "PDF 第14页 Table 2", [link("S2", "USART/UART 表", "T4.R3")]),
      ("S3", "PDF 第10页 Table 2 及脚注 5", [link("S3", "USART 表", "T1.R8"), link("S3", "脚注", "P206")])]),
    (12,
     ["2 × SPI / 2 × I2C", "3 × SPI（其中 2 个可复用 I2S）/ 3 × I2C", "1 × SPI / 1 × I2C"],
     [("S1", "PDF 第10页 Table 2，Cx 列", [link("S1", "SPI", "T3.R5"), link("S1", "I2C", "T3.R6")]),
      ("S2", "PDF 第14页 Table 2 及 SPI/I2S 脚注", [link("S2", "SPI/I2S", "T4.R1"), link("S2", "I2C", "T4.R2")]),
      ("S3", "PDF 第10页 Table 2 及脚注 3、4", [link("S3", "SPI", "T1.R6"), link("S3", "I2C", "T1.R7")])]),
    (13,
     ["1 × CAN 2.0B；1 × USB 2.0 FS；以太网未列出", "2 × CAN 2.0B；USB OTG FS/HS；10/100 Ethernet MAC（MII/RMII，需外部 PHY）", "具体型号表未列 CAN / USB / 以太网"],
     [("S1", "PDF 第1页 Advanced connectivity/communication interfaces 与第10页 Table 2", [link("S1", "第1页", "page1"), link("S1", "Table 2", "T3.R8")]),
      ("S2", "PDF 第1页 Advanced connectivity；第13～14页 Table 2。Ethernet 为 MAC，MII/RMII 需外部 PHY", [link("S2", "第1页", "page1"), link("S2", "Ethernet", "T3.R5")]),
      ("S3", "PDF 第10页具体型号表仅列 SPI/I2C/USART；未列出按未找到处理，不写成数值 0", [link("S3", "Table 2", "T1")])]),
    (14,
     ["2.0～3.6 V", "1.8～3.6 V；特定外部监控与 0～70 °C 条件下可降至 1.7 V", "2.4～3.6 V"],
     [("S1", "PDF 第10页 Table 2 Operating voltage", [link("S1", "供电表", "T3.R13")]),
      ("S2", "PDF 第14页 Table 2 及脚注 3；1.7 V 有附加条件，不能当作通用推荐值", [link("S2", "供电表", "T4.R14"), link("S2", "脚注", "P332")]),
      ("S3", "PDF 第10页 Table 2 Operating voltage", [link("S3", "供电表", "T1.R12")])]),
    (15,
     ["-40～+85 °C（订货代码 6）；结温范围见系列表", "-40～+85 °C / -40～+105 °C（系列表；具体订货温度代码需复核）", "-40～+85 °C（订货代码 6）；结温 -40～+105 °C"],
     [("S1", "PDF 第107页订货信息：6=-40～85 °C；第10页 Table 2 列系列结温范围", [link("S1", "订货信息", "H118"), link("S1", "温度表", "T3.R14")]),
      ("S2", "PDF 第14页 Table 2 为系列温度范围；具体订货代码仍需在订货信息中复核", [link("S2", "温度表", "T4.R15")]),
      ("S3", "PDF 第88页订货信息：6=-40～85 °C；第10页 Table 2 列结温范围", [link("S3", "订货信息", "H132"), link("S3", "温度表", "T1.R13")])]),
    (16,
     ["Sleep / Stop / Standby", "Sleep / Stop / Standby", "Sleep / Stop / Standby"],
     [("S1", "PDF 第1页 Low-power", [link("S1", "第1页", "page1")]),
      ("S2", "PDF 第1页 Low power", [link("S2", "第1页", "page1")]),
      ("S3", "PDF 第1页 Reset and power management", [link("S3", "第1页", "page1")])]),
    (17,
     ["价格、库存、交期、实测功耗、EMC、软件兼容性：需另行确认", "价格、库存、交期、实测功耗、EMC、软件兼容性：需另行确认", "价格、库存、交期、实测功耗、EMC、软件兼容性：需另行确认"],
     [("S1", "这些项目不作为器件事实填值；须由采购、硬件和软件负责人补充证据", []),
      ("S2", "这些项目不作为器件事实填值；须由采购、硬件和软件负责人补充证据", []),
      ("S3", "这些项目不作为器件事实填值；须由采购、硬件和软件负责人补充证据", [])]),
]

for r, values, evidence in rows:
    for i, value in enumerate(values):
        alias, note, links = evidence[i]
        put(f"T0.R{r}.C{i+2}", value, f"【{alias}】{note}", links)

scores = [
    (1, ["2.71", "5.00", "2.14"], "运算性能 = 1 + 4 × 最高主频 / 168；72、168、48 MHz 分别来自 S1/S2/S3 的具体型号表。"),
    (2, ["1.45", "5.00", "1.10"], "存储 = 1 + 4 × [0.5 × Flash/512 + 0.5 × SRAM/196]；F407 SRAM 按 192+4=196 KB，其余为 20 KB、4 KB。"),
    (3, ["4", "5", "2"], "演示规则：同时有 CAN、USB、Ethernet 为 5；有 CAN+USB 而无 Ethernet 为 4；仅 USART/SPI/I2C 为 2。该规则是演示假设，不是数据手册评价。"),
    (4, ["3.58", "5.00", "2.79"], "ADC = 1 + 4 × [0.5 × 外部通道/16 + 0.5 × ADC 数/3]；分别使用 10/2、16/3、9/1。"),
    (5, ["4", "2", "5"], "演示应用假设：20 引脚 TSSOP=5，48 引脚 LQFP=4，100 引脚 LQFP=2。仅表示小封装偏好，不代表成本或价格。"),
    (6, ["待评估", "待评估", "待评估"], "价格、供应、实测功耗、EMC、软件兼容性缺少共同依据，本项不评分；总分时剔除该 10% 权重。"),
    (7, ["3.01 / 5", "4.67 / 5", "2.31 / 5"], "前五个维度加权小计除以 0.90 重新归一化：F103=2.7069/0.90；F407=4.2000/0.90；F030=2.0751/0.90。"),
]
for r, values, note in scores:
    for i, value in enumerate(values):
        put(f"T1.R{r}.C{i+2}", value, "【评分口径】" + note, [])

(ROOT / "ops.json").write_text(json.dumps(ops, ensure_ascii=False, indent=2), encoding="utf-8")
print("operations:", len(ops))
print("output:", ROOT / "ops.json")
