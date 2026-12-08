# RV32 SoC 后端输入

> 本页 SoC/IO 数据对应 WDG 接入时的 H7CR/N55 版本，源与证据绑定入口见
> [集成验收](../../docs/WDG_INTEGRATION.md)。当前 CDG/9T 使用 [ECC 流程](../ecc/README.md)，
> 不能继承旧版时序通过结论。ECC 保留并审计本目录 SDC 中的设计接口预算和时序例外。


旧流程命令从仓库根目录执行，目标为 CX55 H7CR 标准单元、N55 3.3 V IO，
32 个 `ics55_ecos_sram_512x32_m4_vt2_ports` 宏构成 64 KiB SRAM。

## 输入及复现

| 层级 | 综合顶层 | RTL filelist | 约束 |
|---|---|---|---|
| 内部 SoC | rv32_soc | rtl/rv32_soc.f | synthesis.sdc / sta.sdc |
| 芯片信号边界 | rv32_asic_top | rtl/rv32_chip.f | chip_sta.sdc |

综合默认 `SRAM_SIM_MODEL=0`。真实 SRAM/IO 由匹配 Liberty 链接，仿真模型不送综合。
芯片包含外部时钟、异步复位输入和两级同步释放；不含 PLL、供电 pad、ESD 环和 DFT。

```sh
python3 sim/rv32/soc_synth.py
python3 sim/rv32/soc_close.py
python3 sim/rv32/flash_budget.py
python3 sim/rv32/soc_gate.py
python3 ip/gpio/eval/pad_timing.py
python3 sim/rv32/chip_synth.py
python3 sim/rv32/chip_close.py
python3 sim/rv32/chip_sweep.py
```

以上命令从项目根目录执行。输出分别在 `build/rv32_soc/eval`、
`build/rv32_soc/gate`、`build/rv32_chip/eval`；包括网表、Liberty 来源、
逐角 STA 日志、源文件/网表/约束 SHA256，以及修复连通性核对记录。
`soc.v`、`chip.v` 为评估网表。实际物理流程可以从 RTL/原始映射网表开始，
按真实布局重做驱动、hold 和时钟树，不应将这些预布局缓冲数量视为最优实现。

## 当前评估配置

SYS 100 MHz、SPI 50 MHz；setup uncertainty 0.20 ns、hold uncertainty 0.10 ns。
CPU 独立评估采用不同的接口预算，不能直接代替 SoC/芯片结论。

内部 SoC 保留五个标准单元/SRAM 匹配角：TT 1.2 V/25°C、SS 1.08 V/−40°C、
SS 1.08 V/125°C、FF 1.32 V/−40°C、FF 1.32 V/125°C。
带 N55 IO 的正式验收只使用 TT 1.2 V/3.3 V/25°C，由 [io_corners.json](io_corners.json)
选择。常规包外负载为 5 pF，GPIO 为 0.5 pF，GPIO 最大输出延迟预算为 0.5 ns。
内部标准单元目标转换时间 0.75 ns；宏保留自身更严的 Liberty 限制；
包外 IO 使用 N55 库的转换时间限制，不能套用内部 50 fF 负载预算。
I²C 使用原生开漏控制，输入和输出路径分别建模；5 pF 是 STA 负载假设，
实际被动上拉的 RC 与器件时序必须另行检查。

| 边界 | 最差 setup | 最差 hold | 转换时间/扇出违例 |
|---|---:|---:|---:|
| 内部 SoC，10 ns | +3.7539 ns | +0.0250 ns | 0 |
| 内部 SoC，8 ns | +2.4933 ns | +0.0250 ns | 0 |
| 内部 SoC，6.666667 ns | +1.1600 ns | +0.0250 ns | 0 |
| 带 N55 IO，TT，10 ns | +3.6363 ns | +0.0523 ns | 0 |

开发目标为 SYS 125 MHz/SPI 62.5 MHz；150 MHz 为探索配置。
默认约束和基础仿真仍使用 100 MHz，其他频率通过 `SYS_PERIOD_NS` 显式覆盖，
并使用匹配主频的 UART 固件配置。开发目标不代表物理签核或量产频率承诺。

全部 SDC 固定 MISO 最大外部预算为 8.1 ns（Flash 7 ns + 板级 1.1 ns），
不会随时钟加快而缩减器件响应预算。`ip/spi_fast` 使用 PCLK 下降沿采样，
有效样本距前一个 SCK 下降沿两个 PCLK 周期；中间样本被忽略。
该边沿间隔和无效样本非干扰性质通过实际 RTL 的归纳证明，入口为
`make rv32-flash-formal`。hold 检查仍保留下一 SCK 下降沿发出的新数据。
`flash_budget.py` 单独核对 150 MHz 的固定外部预算；整机最差路径还包括 CPU、
复位分发及取指接口，不能只看内部 MISO 的余量。

带 N55 IO 的 TT 扫描固定 Flash 外部预算 8.1 ns、常规包外负载 5 pF，GPIO 负载
0.5 pF、最大输出延迟 0.5 ns。下面为 TT 结果，原始电气规则检查无违例，未设置 GPIO 豁免。
时钟树为等深电气缓冲树，没有物理布线寄生。

| SYS / SPI | TT setup | TT hold | 电气违例 |
|---|---:|---:|---:|
| 100 / 50 MHz | +3.6363 ns | +0.0523 ns | 0 |
| 120 / 60 MHz | +2.8030 ns | +0.0523 ns | 0 |
| 125 / 62.5 MHz | +2.6363 ns | +0.0523 ns | 0 |
| 150 / 75 MHz | +1.3367 ns | +0.0523 ns | 0 |

150 MHz 的 TT 限制路径为 SPI MOSI 输出接口。
全 IO PVT、实际 CTS、寄生和 OCV 仍需后续评估；降低频率不能修复 hold。
逐路径报告与完整输入摘要位于 `build/rv32_chip/frequency`。

当前修复后内部 SoC 实例面积约 0.614402 mm²，73,625 个物理单元（含 32 个 SRAM）。
带 IO 和电气评估时钟树约 0.781480 mm²，76,820 个物理单元（含 32 个 SRAM、19 个 IO）。
计数排除 Yosys `$scopeinfo` 元数据；面积为 Liberty 单元面积之和，非 core/die 面积。
SRAM 宏面积之和约 0.480858 mm²，未计利用率、供电环、pad 间距或布线空间。

## 验证与限制

缓冲修复通过剥离恒等门逐一核对全部原始单元的端口连接，驱动调整核对真实
Liberty 的布尔函数。芯片时钟树采用等深非反相缓冲，仅用于电气负载评估，
尚无布局、线长、真实偏斜和寄生信息，不是物理 CTS。

OpenSTA 的未约束端点逐项核对：SRAM MARE/MAR 固定配置、常量 D 输入、
UART/I²C/GPIO/Timer 首级异步输入和 SPI 生成时钟输出。出现其他端点会使评估失败。
SPI multicycle 来自控制器有效采样边沿；没有用放宽周期或假路径消除内部 hold。
包外 reset 的例外仅覆盖复位同步器的异步置位入口，下游同步释放仍检查恢复/移除。

整 SoC 的 RTL、原厂 SRAM 模型及修复网表均完成 Flash 启动、SRAM/字节掩码、
八条 M 指令及除零/溢出、定时器/软件中断、I²C 读写/延展/共享外部中断、UART 接收中断和退出回归。
固件使用 RV32IMC 编译并含压缩指令，实际执行乘除预期值由独立 Python 整数模型生成。
网表标准单元由同一 Liberty 导出逻辑模型，
未回标标准单元/互连 SDF；原厂 SRAM 保留内部时序事件。
CPU 的 RTL 和映射网表各通过 100 项 Spike 差分、160 次 ACT4/Sail 自检；
两层的周期/退休结果逐项一致。乘除单元两层各检查 810,820 次操作，
另有 CSR 计数器、压缩指令和有限范围形式专项。

机器定时器采用 8 位分段与寄存进位条件，完整 64 位计数及半字写入语义经过
归纳证明。外设状态机通过对原始参考实现的逐周期等价检查，UART/Flash 的接口
控制和有效响应语义一致；实际 RTL 与 CX55 外设网表运行同一独立整数计分板。
验证范围、模型抽象及复现命令见 [SoC 验证](../../sim/rv32/README.md)。
带真实 IO 后，150 MHz 由 SCK/Flash/MISO 往返限制。核内的 32/36 位
加法器采用保留节点的平衡前缀结构，完整输入域的加法数学等价经过证明。
继续提频需联合核内阈值计算、SPI 时钟关系及包外预算评估，不能直接将独立核
推导频率作为整机运行配置。

流片前仍需：实际 P&R/CTS/SPEF、多角 OCV 和时序签核、CDC/RDC、
扫描链/ATPG、SRAM MBIST/维修策略、PG/POC/ESD/padframe、功耗及 IR/EM、
DRC/LVS、复位最小脉宽与封装/板级 SPI 时序确认。当前结果不代表这些项目已经通过。

WDG 和软件复位由内部保持控制器接入，原因寄存器保留在冷复位域；
接入与严格重启回归见 [WDG 接入](../../docs/WDG_INTEGRATION.md)。
物理布局/CTS/布线试跑入口见 [OpenROAD 流程](../physical/README.md)，
其结果与上面的预布局 STA 分开报告。
