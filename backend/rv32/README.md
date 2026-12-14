# RV32 约束文件

`synthesis.sdc`、`sta.sdc` 和 `chip_sta.sdc` 分别描述综合、内部 SoC 和带 IO 边界。
基础 SYS 周期为 10 ns，SPI 为 SYS/2；端口预算、同步器例外及采样关系须与实际顶层匹配。

RV32 的 9TSVT/CDG 综合、STA 和物理运行使用 [当前后端入口](../ics55_main/README.md)。
该入口固定库组合并生成各视图实际执行的约束，逐一核对端点身份。
`sim/rv32/soc_synth.py` 支持显式指定标准单元库、输出目录和 ABC 输入驱动。

独立核与 IP 的预布局预算各自定义，不能直接作为整芯片频率或物理签核结论。
