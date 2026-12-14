# 外设组合评估工具

工具使用简单核、无 RAM/cache 的独立 SoC 顶层。`uart_opt` 组合 UART 与 spi_fast，
`general` 组合 UART 与通用 Flash IP。根目录默认简单核目标使用 `uart_opt` 对应实现。

UART 窗口为 `0x10000000..7`，Flash 映射为 `0x30000000..0x30ffffff`。
`general` 还提供 `0x10000100..0x100001ff` 命令 CSR，接受对齐 LW/SW。
只连接 CS0，IRQ 不接入简单核。

从本目录执行单配置评估：

```sh
python3 evaluate.py uart_opt
python3 timing_limit.py uart_opt
python3 simulate.py uart_opt
python3 simulate.py uart_opt --gate
```

将参数换为 `general` 可评估通用 Flash 组合。约束分别位于 `constraints/` 和
`general/constraints/`。SYS 100 MHz、映射读 SCK 50 MHz，外部预算按器件和板级输入建立。
数据、网表、日志及输入摘要位于 `build/`。门级使用单元功能模型，不包含 SDF、CTS 或寄生提取。
