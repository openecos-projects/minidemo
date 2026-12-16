# 实现配置与验收状态

本分支提供 RV32IMC、64 KiB SRAM、UART、SPI Flash、I²C、PLIC、GPIO/PINMUX、
Timer、PWM、WDG/复位管理的 9TSVT/CDG 实现入口。目标为 SYS 100 MHz / SPI 50 MHz。

当前源码的完整物理验收需要独立运行并通过输入内容审计。
[results.json](results.json) 记录此状态，不提供未经当前输入核对的面积、时序或 DRC 接受结论。

流程涵盖内部 SoC 的综合及五角 STA、CTS、信号布线、独立 DRC/连通性、
物理网表等价、估算 RC 覆盖，以及 CDG 顶层映射与门级功能检查。
运行方法、库配置、资源限制及局部几何修复见 [流程说明](README.md)。

以新运行名保存原始证据，执行 `summarize.py --run <name> --require-clean` 后，
才能将结果归属于当前输入。完整 IO/PG/ESD 环、提取寄生、OCV 及 foundry DRC/LVS
不属于本实现入口的已验收范围。
