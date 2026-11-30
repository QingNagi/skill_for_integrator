# STM32 选型参数获取与对比

对比型号：STM32F103C8T6 / STM32F407VET6 / STM32F030F4P6TR

文档性质：数据手册参数整理与选型方法演示；所有器件事实须附 PDF 来源页序。

# 1. 选型目标与边界

演示应用：3.3 V 工业数据采集与通信控制器。价格、库存、实测功耗、EMC 与软件兼容性不在本批资料中时应列为待确认项。

结论摘要：在本演示假设下，STM32F407VET6 以 4.67/5 的归一化得分成为高性能与丰富接口候选；STM32F103C8T6 以 3.01/5 成为需要 CAN/USB 的基础控制候选；STM32F030F4P6TR 以 2.31/5 成为小封装候选。分数不包含价格、供应与实测功耗。

# 2. 核心参数对比矩阵

| 类别 | 对比项 | STM32F103C8T6 | STM32F407VET6 | STM32F030F4P6TR | 来源与审核说明 |
|---|---|---|---|---|---|
| 基本信息 | 内核 / 最高主频 | Arm Cortex-M3；72 MHz | Arm Cortex-M4 + FPU；168 MHz | Arm Cortex-M0；48 MHz | S1 PDF 第1页 Features；第10页 Table 2 CPU frequency；S2 PDF 第1页 Features；第14页 Table 2 Maximum CPU frequency；S3 PDF 第1页 Features；第10页 Table 2 Max. CPU frequency |
| 基本信息 | Flash / SRAM | 64 KB Flash / 20 KB SRAM | 512 KB Flash / 192 KB 系统 SRAM + 4 KB 备份 SRAM | 16 KB Flash / 4 KB SRAM | S1 PDF 第10页 Table 2，STM32F103Cx 的 64 KB 档；SRAM 20 KB；S2 PDF 第13页 Table 2，STM32F407Vx 的 512 KB 档；系统 192 KB + 备份 4 KB；S3 PDF 第10页 Table 2，STM32F030F4 列 |
| 基本信息 | 封装 / 引脚数 | LQFP48；48 引脚（C=48，T=LQFP） | LQFP100；100 引脚（Vx） | TSSOP20；20 引脚（F=20，P=TSSOP） | S1 PDF 第10页 Table 2；第107页订货信息：C=48 引脚，T=LQFP；S2 PDF 第14页 Table 2，STM32F407Vx 对应 LQFP100；S3 PDF 第10页 Table 2；第88页订货信息：F=20 引脚，P=TSSOP |
| 计算控制 | GPIO 数量 | 37 GPIO | 82 GPIO | 15 GPIO | S1 PDF 第10页 Table 2，STM32F103Cx 列；S2 PDF 第14页 Table 2，STM32F407Vx 列；S3 PDF 第10页 Table 2，STM32F030F4 列 |
| 计算控制 | 定时器类型与数量 | 3 个通用 16 位 + 1 个高级控制定时器；另有 SysTick | 10 个通用 + 2 个高级 + 2 个基本定时器；另有 SysTick | 4 个通用 16 位 + 1 个高级控制；无基本定时器；另有 SysTick | S1 PDF 第1页 Seven timers；第10页 Table 2；S2 PDF 第13页 Table 2：通用/高级/基本定时器数量；S3 PDF 第10页 Table 2，F4 列及脚注：TIM15 不存在 |
| 计算控制 | DMA / 看门狗 / RTC | 7 通道 DMA；独立 + 窗口看门狗；RTC | 16 流 DMA；IWDG + WWDG；RTC | 5 通道 DMA；独立 + 系统看门狗；RTC | S1 PDF 第1页 DMA、watchdog 与 RTC/32 kHz 描述；S2 PDF 第1页 General-purpose DMA；第13页 Table 2 IWDG/WWDG/RTC；S3 PDF 第1页 DMA、watchdog 与 RTC 描述 |
| 计算控制 | 调试接口 | SWD + JTAG | SWD + JTAG + Cortex-M4 ETM | SWD | S1 PDF 第1页 Debug mode；S2 PDF 第1页 Debug mode；S3 PDF 第1页 Serial wire debug |
| 模拟能力 | ADC 分辨率 / 通道数 | 2 × 12 位 ADC；10 通道（Cx） | 3 × 12 位 ADC；16 通道（Vx） | 1 × 12 位 ADC；9 外部 + 2 内部通道 | S1 PDF 第10页 Table 2，Cx 列为 2 个 ADC、10 通道；S2 PDF 第14页 Table 2，Vx 列为 3 个 ADC、16 通道；S3 PDF 第10页 Table 2，F4 列为 9 外部 + 2 内部通道 |
| 模拟能力 | ADC 转换速率 | 1 µs（原文为转换时间） | 2.4 MSPS；三重交错模式 7.2 MSPS | 1.0 µs（原文为转换时间） | S1 PDF 第1页：2×12-bit、1 µs A/D converters；S2 PDF 第1页：3×12-bit、2.4 MSPS；triple interleaved 7.2 MSPS；S3 PDF 第1页：one 12-bit、1.0 µs ADC |
| 模拟能力 | 比较器 / DAC / 温度传感器 | 温度传感器；比较器/DAC：已核对页未列出 | 2 × 12 位 DAC；温度传感器；比较器未列出 | 温度传感器（ADC_IN16）；比较器/DAC：已核对页未列出 | S1 PDF 第1页 ADC 项明确列出 Temperature sensor；未列出不等于所有资料证明不存在；S2 PDF 第1页明确列出 2×12-bit D/A converters；第18页框图含温度传感器；S3 PDF 第17页 3.10.1：温度传感器内部连接 ADC_IN16 |
| 通信接口 | USART / UART | 3 × USART | 4 × USART + 2 × UART | 1 × USART（USART2～USART6 不存在） | S1 PDF 第10页 Table 2，Cx 列；S2 PDF 第14页 Table 2；S3 PDF 第10页 Table 2 及脚注 5 |
| 通信接口 | SPI / I2C | 2 × SPI / 2 × I2C | 3 × SPI（其中 2 个可复用 I2S）/ 3 × I2C | 1 × SPI / 1 × I2C | S1 PDF 第10页 Table 2，Cx 列；S2 PDF 第14页 Table 2 及 SPI/I2S 脚注；S3 PDF 第10页 Table 2 及脚注 3、4 |
| 通信接口 | CAN / USB / 以太网 | 1 × CAN 2.0B；1 × USB 2.0 FS；以太网未列出 | 2 × CAN 2.0B；USB OTG FS/HS；10/100 Ethernet MAC（MII/RMII，需外部 PHY） | 具体型号表未列 CAN / USB / 以太网 | S1 PDF 第1页 Advanced connectivity/communication interfaces 与第10页 Table 2；S2 PDF 第1页 Advanced connectivity；第13～14页 Table 2。Ethernet 为 MAC，MII/RMII 需外部 PHY；S3 PDF 第10页具体型号表仅列 SPI/I2C/USART；未列出按未找到处理，不写成数值 0 |
| 电气环境 | 推荐供电电压 | 2.0～3.6 V | 1.8～3.6 V；特定外部监控与 0～70 °C 条件下可降至 1.7 V | 2.4～3.6 V | S1 PDF 第10页 Table 2 Operating voltage；S2 PDF 第14页 Table 2 及脚注 3；1.7 V 有附加条件，不能当作通用推荐值；S3 PDF 第10页 Table 2 Operating voltage |
| 电气环境 | 工作温度范围 | -40～+85 °C（订货代码 6）；结温范围见系列表 | -40～+85 °C / -40～+105 °C（系列表；具体订货温度代码需复核） | -40～+85 °C（订货代码 6）；结温 -40～+105 °C | S1 PDF 第107页订货信息：6=-40～85 °C；第10页 Table 2 列系列结温范围；S2 PDF 第14页 Table 2 为系列温度范围；具体订货代码仍需在订货信息中复核；S3 PDF 第88页订货信息：6=-40～85 °C；第10页 Table 2 列结温范围 |
| 电气环境 | 低功耗模式 | Sleep / Stop / Standby | Sleep / Stop / Standby | Sleep / Stop / Standby | S1 PDF 第1页 Low-power；S2 PDF 第1页 Low power；S3 PDF 第1页 Reset and power management |
| 风险边界 | 资料未提供或需设计确认项 | 价格、库存、交期、实测功耗、EMC、软件兼容性：需另行确认 | 价格、库存、交期、实测功耗、EMC、软件兼容性：需另行确认 | 价格、库存、交期、实测功耗、EMC、软件兼容性：需另行确认 | 价格、库存、交期、实测功耗、EMC、软件兼容性不在三份数据手册中；须由采购、硬件和软件负责人补充证据，不作为器件事实填值。 |


# 3. 场景化选型分析

成本与基础控制优先：若应用需要 CAN 或 USB，STM32F103C8T6 可进入下一轮评估；若这些接口不需要且 20 引脚、16 KB Flash、4 KB SRAM 已足够，STM32F030F4P6TR 也可进入评估。三份资料没有价格信息，因此不能据此断言哪款成本最低。

高性能、较大存储与丰富接口优先：STM32F407VET6 在本示例中优先进入下一轮评估。其 168 MHz Cortex-M4+FPU、512 KB Flash、192+4 KB SRAM、Ethernet MAC、USB OTG 和更多定时器/ADC 资源与该目标最直接匹配。

小封装、较少引脚与简单控制优先：STM32F030F4P6TR 的 TSSOP20、15 个 GPIO、1 个 SPI、1 个 I2C 和 1 个 USART 更适合作为小封装候选；但必须检查接口数量和 16 KB/4 KB 存储是否满足固件需求。

# 4. 加权评分示例

评分仅演示方法。权重：运算性能 25%，存储 20%，通信与控制外设 20%，ADC/模拟资源 15%，封装与项目约束 10%，资料完整性与风险 10%。缺少共同口径的项不得强行评分。

| 评分维度 | 权重 | STM32F103C8T6 | STM32F407VET6 | STM32F030F4P6TR | 评分规则与依据 |
|---|---|---|---|---|---|
| 运算性能 | 25% | 2.71 | 5.00 | 2.14 | 运算性能 = 1 + 4 × 最高主频 / 168；72、168、48 MHz 分别来自 S1/S2/S3 的具体型号表。 |
| 存储能力 | 20% | 1.45 | 5.00 | 1.10 | 存储 = 1 + 4 × [0.5 × Flash/512 + 0.5 × SRAM/196]；F407 SRAM 按 192+4=196 KB，其余为 20 KB、4 KB。 |
| 通信与控制外设 | 20% | 4 | 5 | 2 | 演示规则：同时有 CAN、USB、Ethernet 为 5；有 CAN+USB 而无 Ethernet 为 4；仅 USART/SPI/I2C 为 2。该规则是演示假设，不是数据手册评价。 |
| ADC / 模拟资源 | 15% | 3.58 | 5.00 | 2.79 | ADC = 1 + 4 × [0.5 × 外部通道/16 + 0.5 × ADC 数/3]；分别使用 10/2、16/3、9/1。 |
| 封装与项目约束 | 10% | 4 | 2 | 5 | 演示应用假设：20 引脚 TSSOP=5，48 引脚 LQFP=4，100 引脚 LQFP=2。仅表示小封装偏好，不代表成本或价格。 |
| 资料完整性与风险 | 10% | 待评估 | 待评估 | 待评估 | 价格、供应、实测功耗、EMC、软件兼容性缺少共同依据，本项不评分；总分时剔除该 10% 权重。 |
| 加权结果 | 100% | 3.01 / 5 | 4.67 / 5 | 2.31 / 5 | 前五个维度加权小计除以 0.90 重新归一化：F103=2.7069/0.90；F407=4.2000/0.90；F030=2.0751/0.90。 |


计算说明：风险维度缺少共同证据，标记为待评估并从总分中剔除；其余 90% 权重除以 0.90 重新归一化。得分仅用于演示透明的比较方法，不是器件质量排名。


# 5. 结论、风险与后续确认

推荐进入下一轮评估的型号及理由：高性能与丰富接口场景优先评估 STM32F407VET6；需要 CAN/USB 且成本敏感的场景评估 STM32F103C8T6；小封装、简单控制场景评估 STM32F030F4P6TR。

仍需项目负责人确认的事项：一是目标板卡的引脚复用、外部 PHY/收发器与存储需求；二是实际功耗、热、EMC 和软件移植验证；三是价格、库存、交期和生命周期。STM32F407VET6 的具体订货温度代码也应在订货信息页再次复核。

结论边界：本报告不构成采购、量产或安全完整性结论。

来源范围：S1 共 116 个 PDF 文件页，S2 共 185 页，S3 共 91 页。本示例优先使用第 1 页特性摘要和具体型号/封装表；“未列出”不等于证明器件绝对不存在该能力，审核时可继续扩大检索范围。
