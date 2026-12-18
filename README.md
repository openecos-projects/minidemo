# minidemo

可综合的 RISC-V SoC：RV32IMC + Zicsr + Zifencei、M 模式、五级顺序流水、64 KiB CX55 SRAM、4 KiB 生成器 ROM 宏、
UART、ROM 校验 Flash 镜像启动、机器定时器和软件中断。外设包括 I²C、PLIC、GPIO/PINMUX、通用 Timer、四路 PWM、WDG/复位管理。
芯片信号顶层采用 CDG IO，包含 19 个信号 pad。功能、时序和物理检查分别验收。

固定配置为 ICS55 9TSVT/CDG、SYS 100 MHz、SPI 50 MHz。
[主线验收报告](backend/ics55_main/RESULTS.md)列出设计与工具输入、功能覆盖、内部信号布线、
五角估算时序及未完成的全芯片签核项。[内部版图预筛](backend/ics55_main/drc/README.md)
说明如何复现严格重布、金属填充和两套密度梯度检查。
[应用基准](sw/bench/README.md)给出八项工作负载和启动代价。

## 快速开始

按 [环境配置](docs/SETUP.md) 设置工具和库路径，从仓库根目录执行：

```sh
make rv32-test
make rv32-lint
make rv32-vendor-test rv32-chip-test
```

冷复位和暖复位释放前设置 GPIO0。正常启动保持低电平到 Flash 首次片选，UART 恢复保持高电平到 ROM 打印启动提示。
Flash 使用带 CRC 的镜像，`make rv32-test` 自动生成。
改变主频须同步设置 UART 除数并重新运行对应配置验证。ROM 恢复固件按 100 MHz 编译。
仿真流程见 [SoC 验证](sim/rv32/README.md)，实现配置见 [后端说明](backend/ics55_main/README.md)。

## 设计与接口

| 设计边界 | 顶层 | filelist |
|---|---|---|
| 处理器 | `rv32_core` | `rtl/rv32_core.f` |
| 内部 SoC | `rv32_soc` | `rtl/rv32_soc.f` |
| 芯片信号顶层 | `rv32_asic_top` | `rtl/rv32_chip.f` |

filelist 路径相对仓库根目录。综合链接真实 ROM、SRAM 和 IO 库，功能模型只用于仿真。
地址空间见 [架构说明](docs/RV32_PLAN.md)，接口与配置见各模块文档：

- [处理器](ip/rv32_core/README.md)
- [SRAM](ip/sram/README.md)
- [Boot ROM 与 UART 恢复](ip/bootrom/README.md)
- [UART](ip/uart/README.md)
- [Flash 启动](ip/spi_fast/README.md)
- [通用 Flash IP](ip/spi_flash/README.md)
- [I2C](ip/i2c/README.md)
- [PLIC](ip/plic/README.md)
- [GPIO](ip/gpio/README.md)
- [TIMER](ip/timer/README.md)
- [PWM](ip/pwm/README.md)
- [WDG](ip/wdg/README.md)

SoC 使用 `ip/spi_fast` 的连续映射读；`ip/spi_flash` 提供独立命令、编程、擦除和配置接口。
简单核串口控制台使用 `make run`，`make hello` 输出 `hello ecos`，详见 [演示说明](docs/DEMO.md)。

## 工程组织

`ip/` 放置独立模块及验证，`rtl/` 放置总线和顶层，`sw/rv32/` 与 `sim/rv32/` 放置固件和系统回归。
`lib/` 提供宏视图与模型来源，`backend/` 提供实现流程，`tools/` 提供环境和检查工具。
主线运行统一放在 `build/runs/<run>/`。从 `audit/results.json` 查看验收结果，
从 `physical/routed.odb` 查看主线布线。可选的版图预筛使用独立的 `drc/` 和 `gds/`。
生成结果与机器配置位于忽略的 `build/`、`out/`、`.local/`。

- [验证范围](docs/VERIFICATION.md)：检查方法、输入摘要和验收边界。
- [主线统一验收](docs/MAINLINE_VALIDATION.md)：功能、网表和五角布线检查入口。
- [交接说明](docs/RV32_HANDOFF.md)：设计输入、时钟、复位及实现要求。
- [IP 开发流程](docs/IP_WORKFLOW.md)：独立验证和性能评估、系统接入与验收。
- [外设接入与回归](docs/IP_INTEGRATION.md)覆盖寄存器分配、中断、引脚和性能对比。
- [Git 开发流程](docs/GIT_WORKFLOW.md)：增量分支、提交边界和发布。
- [工艺配置](docs/PDK.md)：9TSVT、CDG IO 和匹配的后端入口。

第三方源码及模型遵循其各自许可证和来源记录。工艺视图的使用与分发遵循相应授权。
