# RV32 开发交接

交接对象为可综合 RTL、固定配置的验证环境、ECC 实现评估流程和约束。
当前 CDG/9T 的状态与交付限制见 [ECC 评估](../backend/ecc/README.md)；旧预布局数据另列供对照。
v0.1.0-rv32imc-dev 对应 M 扩展、CSR 退休及机器控制证明闭合的开发验收。
当前 SoC 已接入 I²C、PLIC、GPIO/PINMUX、Timer、PWM、WDG/复位管理，以下 SoC 数据对应 WDG 接入版本；核级数字沿用未变 CPU 的既有验收。复测范围见
[验证说明](VERIFICATION.md)。开发验收不表示实际流片签核完成。

## 设计配置

- RV32IMC_Zicsr_Zifencei，M-only，特权规范 1.12；32 个通用寄存器，小端，ILP32。
- 五级顺序流水线、旁路、分离指令/数据握手接口，单事务响应支持任意等待。
- Radix-4 Booth–Wallace 乘法，归一化 Radix-4 SRT 除法；单元响应为乘法 4 沿、
  除法 1/4/22 沿。核发射/退休及数据依赖另有开销。
- 64 KiB CX55 SRAM：程序/数据各 32 KiB，32 个 `512x32 mux4` 原厂宏。
- 优化 UART、只读连续映射 `spi_fast`、I²C 主控制器、PLIC、GPIO/PINMUX、通用 Timer、四路 PWM、WDG/复位管理、机器定时器、软件与外部中断。
- 芯片信号边界为十九个 `PDBSDU` CDG 信号 IO，含八个 GPIO/PINMUX pad，异步复位置位、两级同步释放。

ISA、总线契约、CSR 与异常定义见 [核说明](../ip/rv32_core/README.md)。
地址映射与后续工作见 [实施计划](RV32_PLAN.md)。SRAM 原厂模型、Liberty、
LEF、GDS 和生成摘要在 `lib/sram/`；IO 仿真源在 `lib/vendor/`。

## 构建与证据入口

| 用途 | 输入/入口 | 当前产物目录 |
|---|---|---|
| 独立核 | `rtl/rv32_core.f`，顶层 `rv32_core` | `build/rv32_core/` |
| 内部 SoC | `rtl/rv32_soc.f`，顶层 `rv32_soc` | `build/rv32_soc/` |
| 芯片信号顶层 | `rtl/rv32_chip.f`，顶层 `rv32_asic_top` | `build/rv32_chip/` |
| 当前 ECC 实现与检查 | `backend/ecc/prepare.py`、`run_bonded_case.py` | `build/ecc/` |
| 综合/STA | `backend/rv32/synthesis.sdc`、`sta.sdc`、`chip_sta.sdc` | 对应 `eval/` |
| 核差分、ACT4、单元回归 | 核 README 中的 Make/脚本命令 | `build/rv32_core/` |
| M 数学与退休证明 | `ip/rv32_core/formal/m_extension_close.py` | `m_extension_acceptance.json` |
| 基础 RVFI 义务 | `ip/rv32_core/rvfi/audit.py` | `rvfi/acceptance.json` |
| CSR 退休证明 | `ip/rv32_core/rvfi/csr_audit.py` | `rvfi_csr/acceptance.json` |
| 机器模式官方测试 | `ip/rv32_core/archtest/privileged.py audit` | `privileged/acceptance.json` |
| 机器控制证明 | `ip/rv32_core/rvfi/machine_audit.py` | `machine_formal/acceptance.json` |
| 整机及频率回归 | `sim/rv32/README.md` 中的命令 | `build/rv32_soc/frequency/` |
| 当前外设接入验收 | `python3 sim/rv32/ip_acceptance.py --ip wdg` | `build/wdg/soc_acceptance.json` |
| 核基线统一验收 | `python3 sim/rv32/acceptance.py` | `build/rv32_core/acceptance.json` |

全部命令从仓库根目录执行。发布验收不使用 `--allow-incomplete-rvfi`。
验收重查当前源、编译二进制、网表、约束、模型、证明配置、日志与原始见证的摘要，
任何内容不匹配必须重建相应证据。只保留一个 PASS 字样或历史日志不足以验收。
固定工具下载和版本入口为 `tools/archtest_tools.json`、`tools/bootstrap_*.py`。
实际评估版本与工具摘要在 `tools/rv32_environment.json`。工具和授权工艺库路径通过
[环境配置](SETUP.md) 指定；迁移时需匹配版本及输入摘要，或重跑相关评估。
不能沿用与当前输入不匹配的旧结果。

无界证明、BMC 和仿真按各自边界报告：基础 62 项整数/压缩 RVFI 指令检查是
固定检查周期的 BMC；八项 M 结果、CSR 退休及相应局部控制性质使用归纳/组合证明。
这不是全部 ISA、软件、外部存储与物理时序的单一无界证明，也没有对任意总线等待
宣称无条件活性。官方选集通过不等于取得官方认证；条件编译为空的测试单列。

## 评估配置与性能界限

当前 CDG/9T ECC 矩阵采用 SYS 100 MHz / SPI 50 MHz，尚未闭合全部原生检查和工艺签核。

本节历史物理数据对应 N55 IO/H7CR 标准单元；当前 CDG/9T 尚需独立 ECC 验收，
不能继承该版本的频率和时序通过结论。

旧 N55/H7CR 开发推荐为 SYS 125 MHz、SPI 62.5 MHz；115200 baud 的 UART 除数为 68。
默认约束/基础固件仍使用 SYS 100 MHz、除数 54；改变主频必须重编匹配固件。
150 MHz/SPI 75 MHz 作为探索配置，UART 除数 81。
I²C、PLIC、GPIO/PINMUX、Timer、PWM 和 WDG 的地址和本轮验证入口分别见对应接入说明。
GPIO 方向和数据输出统一使用 0.5 ns 最大输出延迟、0.5 pF 外部负载，动态 OE 保持检查。
该旧版带 IO 评估只考虑 TT，GPIO 电气规则无违例；接口条件见 [历史 GPIO pad 时序](GPIO_PAD_TIMING.md)。

Flash/板级输入预算固定 8.1 ns，常规 IO 负载 5 pF。带 IO 的 TT 预布局 STA 在
125 MHz 的 setup 为 +2.6363 ns，150 MHz 为 +1.3367 ns，hold 为 +0.0523 ns。
150 MHz 的 TT 限制路径为 SPI MOSI 输出接口。内部 SoC 的标准单元/SRAM 五角检查独立保留。
实际 CTS、寄生与 OCV 可能改变结论；降低 SYS 频率不能解决 hold 问题。

独立核七角驱动优化的 setup 推导周期为 4.9610 ns，面积 63,208.60 µm²，
29,527 个标准单元。这些结果不构成架构或布局全局最优证明。内部 SoC 实例面积约 0.614402 mm²，73,625 个单元；
带 IO 电气评估顶层约 0.781480 mm²，76,820 个单元。面积包含宏但不含布局空白、
供电环与 pad 间距，不是芯片面积。详细结果和预算见 [后端说明](../backend/rv32/README.md)。

继续提频的主要方向是 SRT 初始化阈值路径、存储选择/复位分发和外部 SPI 往返。
新增流水级须比较实际程序周期及频率，不得只按独立核 MHz 决策。现有已验证的
SRAM 执行与 Flash 启动用例作为后续处理器/IP 迭代回归基线。

## 实际流片前的外部交接条件

| 项目 | 需要补齐的输入与验收证据 |
|---|---|
| 物理实现 | 工艺技术 LEF/布线规则、floorplan、宏/pad 摆放、P&R、真实 CTS、SPEF |
| 时序签核 | 工艺认可角/OCV、真实时钟偏斜、setup/hold/恢复移除、SDF 与复位最小脉宽 |
| 电源与封装 | PG/POC、供电 pad、ESD/padframe、封装/板级负载和 SPI 时序参数 |
| 可测性 | scan/ATPG、测试模式约束、SRAM MBIST/维修策略及覆盖报告 |
| 时钟复位 | CDC/RDC 工具与规则、同步器物理约束、复位释放/掉电策略 |
| 物理签核 | 工艺 DRC/LVS 规则与报告、功耗活动、IR/EM 及电源完整性 |

这些项目没有被开源预布局 STA 或零延迟网表仿真替代。当前十九个 IO 顶层也不包含
完整供电/ESD padframe；后端须按真实工艺方案完成集成后方可送片。

WDG 和软件复位由内部保持控制器接入，原因寄存器保留在冷复位域；
接入与严格重启回归见 [WDG 接入](WDG_INTEGRATION.md)。
物理布局/CTS/布线试跑入口见 [OpenROAD 流程](../backend/physical/README.md)，
其结果与上面的预布局 STA 分开报告。

当前内部 SoC 已完成详细信号布线、物理网表等价与 TT 估算 RC 时序检查。
125 MHz 下 setup +2.2987 ns、hold +0.0480 ns，名义电气违例为零；
47,850 个实例（含 32 SRAM），工具报告实例面积约 0.622412 mm²。
未做寄生提取，时序沿用全局布线 RC 估算。R/C 各增大 25% 后虽仍满足
setup/hold，但出现电气违例，不能外推签核裕量。

路由器报告零 DRC，独立回读全设计检查仍有 18 个金属间距标记，故物理验收
保持 `NOT_CLOSED`。结果在 `build/physical/wdg_detail_checked/`，完整边界、
命令和指标见 [物理实现说明](../backend/physical/README.md)。完整 IO/PG、
提取、SDF 和工艺签核尚未完成；以上数据与预布局结果不混用。
