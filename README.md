# minidemo

一个从简单总线 SoC 演进而来的可复用 RISC-V 处理器与 SoC 工程。当前主线实现
**RV32IMC + Zicsr + Zifencei、M 模式、64 KiB CX55 SRAM、UART、I²C、PLIC、GPIO/PINMUX、通用 Timer、四路 PWM、WDG/复位管理、SPI Flash 启动与机器中断**，
提供 Verilator/Icarus 仿真、Spike/Sail 对照、分层形式验证和 ECC 实现评估流程。

当前后端采用固定版本的 ECC、ICS55 PDK main 的 9T 标准单元和 CDG IO。
七个增量分支按每分支一组基本配置、两组优化配置进行有限评估，见 [ECC 配置矩阵](backend/ecc/reports/evaluation_matrix.md)。结果不表示流片签核通过。
原 Yosys/OpenSTA/OpenROAD 结果单独保留用于历史对照；验证边界见 [验证说明](docs/VERIFICATION.md)。

## 快速开始

需要 GNU Make、Python 3、C++ 编译器、Verilator 和匹配固件的 RISC-V 工具链。
按 [环境配置](docs/SETUP.md) 设置工具与可选工艺库路径；以下命令从仓库根目录执行。

```sh
git clone git@github.com:openecos-projects/minidemo.git
cd minidemo

# RV32 SoC：Flash 启动、SRAM、乘除、UART、I²C 与中断自检
make rv32-test
make rv32-lint

# 带原厂 SRAM 模型、带 IO 包装的集成回归
make rv32-vendor-test rv32-chip-test
```

`make rv32-test` 使用默认 SYS 100 MHz / SPI 50 MHz 固件配置，ECC 当前也按此频率评估。
仿真通过不代表该频率已完成物理签核。切换频率必须同步修改 UART 固件除数，并运行对应回归。
见 [SoC 仿真](sim/rv32/README.md) 和 [ECC 约束接入](backend/ecc/README.md)。

仓库也保留轻量演示目标：`make run` 启动简单核 UART 控制台，`make hello`
输出 `hello ecos`。这些目标使用简单核和优化外设，不是 RV32 主线验收入口；
运行方式见 [演示目标](docs/DEMO.md)。

## 硬件组成

| 模块 | 实现 | 入口 |
|---|---|---|
| 处理器 | 五级顺序流水、旁路、RV32IMC、机器异常/中断 | [核说明](ip/rv32_core/README.md) |
| 乘除 | Radix-4 Booth–Wallace / Radix-4 SRT | [形式与数学证明](ip/rv32_core/formal/README.md) |
| SRAM | 32 个 512×32 CX55 宏，程序/数据各 32 KiB | [SRAM](ip/sram/README.md) |
| UART | APB、16550 寄存器、16 字节 TX/RX FIFO、中断 | [UART](ip/uart/README.md) |
| Flash 启动 | 单线 SPI、0x0B 连续映射只读，无 cache | [spi_fast](ip/spi_fast/README.md) |
| 通用 Flash IP | 可复用命令/映射接口，编程、擦除、配置 | [spi_flash](ip/spi_flash/README.md) |
| I²C | APB、读写/重复起始、延展、仲裁检测、中断、原生开漏 IO | [I²C](ip/i2c/README.md) |
| 中断分发 | 31 路、单 M 上下文、标准 claim/complete、边沿队列 | [PLIC](ip/plic/README.md) |
| WDG/复位管理 | 单次喂狗、超时/软件重启、复位原因保持 | [WDG](ip/wdg/README.md) |
| PWM | 四路边沿对齐、16 位分频/周期/阈值、IRQ、GPIO 复用 | [PWM](ip/pwm/README.md) |
| 通用 Timer | 周期 IRQ、外部边沿计数、period/high 捕获 | [Timer](ip/timer/README.md) |
| GPIO/PINMUX | 8 位 GPIO/PINMUX、CDG 双向 IO | [GPIO 集成](docs/GPIO_INTEGRATION.md) |
| 系统 IO | 复位同步释放、其余外设信号 IO | [后端交接](docs/RV32_HANDOFF.md) |

RV32 主线使用 `ip/spi_fast`；通用 Flash IP 是独立集成选项，未接入主线 SoC。

## 目录与文件列表

| 路径 | 用途 |
|---|---|
| `ip/rv32_core/` | 处理器 RTL、接口契约、单元/差分/形式验证 |
| `ip/uart/`、`ip/spi_fast/`、`ip/spi_flash/`、`ip/i2c/`、`ip/sram/` | 可复用 IP 与专项验证 |
| `rtl/` | 总线、外设集成、SoC/IO 顶层及 filelist |
| `sw/rv32/`、`sim/rv32/` | 主线固件与集成验证 |
| `lib/`、`sim/vendor/`、`rtl/vendor/` | 原厂宏、仿真模型和来源/哈希说明 |
| `backend/physical/` | 保留的 H7CR OpenROAD 物理试跑与历史对照 |
| `backend/ecc/` | ECC 独立实现、签核评估计划、锁定输入与报告 |
| `backend/rv32/` | RV32 综合和 STA 约束 |
| `tools/` | 固定参考工具构建、环境配置及仓库检查 |
| `docs/` | 环境、版本、验证、交接和贡献流程 |
| `build/`、`out/`、`.local/` | 本地产物和机器配置，不提交 Git |

| 设计边界 | 综合顶层 | filelist |
|---|---|---|
| 独立处理器 | `rv32_core` | `rtl/rv32_core.f` |
| 内部 SoC | `rv32_soc` | `rtl/rv32_soc.f` |
| 芯片信号顶层 | `rv32_asic_top` | `rtl/rv32_chip.f` |

综合使用真实 SRAM/IO 宏，仿真模型单独加载。filelist 路径相对仓库根目录。

## 版本与文档

项目只有一条开发主线：**原始简单核 + old_ip UART/SPI → 优化外设/IO → RV32IMC SoC**。
最初工程作为首个提交和 `v0.0.0-oldip` 标签保留，当前树不再复制一个发布目录。
独立 IP 验证中的参考实现仍保留，用于功能对照；它们不是第二个工程。

- [版本沿革](docs/VERSIONS.md)：标签、功能阶段和历史版本复现。
- [环境配置](docs/SETUP.md)：工具、PDK、离线依赖与机器设置。
- [IP 开发流程](docs/IP_WORKFLOW.md)：先独立优化验收，再接入整机。
- [WDG 接入](docs/WDG_INTEGRATION.md)：看门狗、复位管理及重启验证。
- [旧物理实现](backend/physical/README.md)：H7CR OpenROAD 对照结果与交付边界。
- [ECC 评估](backend/ecc/README.md)：ICS55 main 的七开发分支实现、参数探索与签核证据。
- [PWM 接入](docs/PWM_INTEGRATION.md)：独立优化、引脚回环与整机验收。
- [Timer 接入](docs/TIMER_INTEGRATION.md)：独立优化及整机验证。
- [GPIO/PINMUX 接入](docs/GPIO_INTEGRATION.md)：软件寄存器、引脚、验证和性能。
- [PLIC 接入](docs/PLIC_INTEGRATION.md)：中断接口、功能修正与评估。
- [I²C 接入](docs/I2C_INTEGRATION.md)：接口、严格验收和 CX55 评估。
- [验证说明](docs/VERIFICATION.md)：测试入口、证据和形式边界。
- [开发交接](docs/RV32_HANDOFF.md)：推荐配置、时序与流片前依赖。
- [Git 维护](docs/GIT_WORKFLOW.md)：功能分支、发布和迁移后的同步。

第三方代码保留各自声明和来源，参见 [原 IP](rtl/vendor/README.md)、
[IO 模型](lib/README.md) 与 [Flash 模型](sim/vendor/n25q/README.md)。
工艺库和宏的获取、访问及分发遵循对应授权；本仓库不授予这些文件额外许可。
