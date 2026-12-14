# RV32 实现约束

目标工艺为 9TSVT 和 CDG，配置见 [工艺说明](../../docs/PDK.md)。
`synthesis.sdc`、`sta.sdc`、`chip_sta.sdc` 分别描述综合、内部 SoC 和带 IO 边界。
基础 SYS 周期为 10 ns，SPI 为 SYS/2；Flash 外部预算固定 8.1 ns。
9T/CDG 的综合、STA、物理实现与结果审计是后续开发项，须使用匹配库、单元名称和端点映射。
