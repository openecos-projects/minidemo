# RV32 SoC 后端输入

开发根目录为 `minidemo_dev`。目标为 CX55 标准单元、N55 3.3 V IO，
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
python3 sim/rv32/soc_gate.py
python3 sim/rv32/chip_synth.py
python3 sim/rv32/chip_close.py
```

以上命令从项目根目录执行。输出分别在 `build/rv32_soc/eval`、
`build/rv32_soc/gate`、`build/rv32_chip/eval`；包括网表、Liberty 来源、
逐角 STA 日志、源文件/网表/约束 SHA256，以及修复连通性核对记录。
`soc.v`、`chip.v` 为评估网表。实际物理流程可以从 RTL/原始映射网表开始，
按真实布局重做驱动、hold 和时钟树，不应将这些预布局缓冲数量视为最优实现。

## 当前评估配置

SYS 100 MHz、SPI 50 MHz；setup uncertainty 0.20 ns、hold uncertainty 0.10 ns。
CPU 独立评估采用不同的接口预算，不能直接代替 SoC/芯片结论。

五个角为 TT 1.2 V/25°C、SS 1.08 V/−40°C、SS 1.08 V/125°C、
FF 1.32 V/−40°C、FF 1.32 V/125°C，SRAM 和 IO 按电压/温度匹配。
IO 电压随角为 3.3/2.97/3.63 V，包外负载假设为 5 pF。
内部标准单元目标转换时间 0.75 ns；宏保留自身更严的 Liberty 限制；
包外 IO 使用 N55 库的转换时间限制，不能套用内部 50 fF 负载预算。

| 边界 | 最差 setup | 最差 hold | 转换时间/扇出违例 |
|---|---:|---:|---:|
| 内部 SoC，10 ns | +3.0978 ns | +0.0250 ns | 0 |
| 内部 SoC，8 ns | +1.0978 ns | +0.0250 ns | 0 |
| 带 N55 IO，10 ns | +2.6530 ns | +0.0251 ns | 0 |

内部 SoC 6.666667 ns 的最差 setup 为 −0.2356 ns。
推荐为 100 MHz；125 MHz 仅完成预布局 STA 扫描，尚未经过对应频率的外部 SPI
功能时序验收和物理实现，不能作为量产配置。

当前修复后内部 SoC 实例面积约 0.588814 mm²，61,254 个物理单元（含 32 个 SRAM）。
带 IO 和电气评估时钟树约 0.671237 mm²，64,667 个物理单元（含 32 个 SRAM、9 个 IO）。
计数排除 Yosys `$scopeinfo` 元数据；面积为 Liberty 单元面积之和，非 core/die 面积。
SRAM 宏面积之和约 0.480858 mm²，未计利用率、供电环、pad 间距或布线空间。

## 验证与限制

缓冲修复通过剥离恒等门逐一核对全部原始单元的端口连接，驱动调整核对真实
Liberty 的布尔函数。芯片时钟树采用等深非反相缓冲，仅用于电气负载评估，
尚无布局、线长、真实偏斜和寄生信息，不是物理 CTS。

OpenSTA 的未约束端点逐项核对：SRAM MARE/MAR 固定配置、常量 D 输入、
UART 首级异步输入和 SPI 生成时钟输出。出现其他端点会使评估失败。
SPI multicycle 来自控制器有效采样边沿；没有用放宽周期或假路径消除内部 hold。
包外 reset 的例外仅覆盖复位同步器的异步置位入口，下游同步释放仍检查恢复/移除。

整 SoC 的 RTL、原厂 SRAM 模型及修复网表均完成 Flash 启动、SRAM/字节掩码、
八条 M 指令及除零/溢出、定时器/软件中断、UART 接收中断和退出回归。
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
当前内部 SoC 最差路径经过处理器写回旁路到 SRAM 控制端，后续提频需联合核与存储
接口评估，不能仅依据定时器或独立核频率推算整机频率。

流片前仍需：实际 P&R/CTS/SPEF、多角 OCV 和时序签核、CDC/RDC、
扫描链/ATPG、SRAM MBIST/维修策略、PG/POC/ESD/padframe、功耗及 IR/EM、
DRC/LVS、复位最小脉宽与封装/板级 SPI 时序确认。当前结果不代表这些项目已经通过。
