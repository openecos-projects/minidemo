# CX55 SPI 时序评估入口

当前只读控制器为 `rtl/spi_fast/spi_flash.v`，独立评估入口为：

```sh
python3 eval/yosys/fast/evaluate.py --sta /path/to/sta
```

从minidemo根目录执行。输出的映射网表和原始报告在 `out/fast_read_io/`、
`out/corners_io/` 和 `out/boundary/`，库为CX55 H7CR。综合映射目标不能代替STA。

[时钟和IO约束说明](opensta/README.md)描述生成时钟、有效采样边沿及外部预算。
[spi_fast验收说明](../../sim/acceptance/REPORT.md)记录确定的配置、性能和覆盖范围。
整机评估使用 [backend](../../backend/REPORT.md) 或
[SoC配置流程](../soc_compare/README.md)，独立IP使用各自目录下的约束与验收入口。

此流程无IO PAD、CTS、SPEF、SI或OCV，不构成物理签核。
