# 验证范围与复现

验证分为 IP 性质、整核退休语义、系统程序和物理时序，分别给出边界。统一入口为
`python3 sim/rv32/acceptance.py`，仅在所有关联证据与输入摘要匹配时接受。
开发部分结果选项不能作为发布验收。

## 当前 CDG/ECC 评估

芯片 IO 已迁移至 PDK main 的 CDG。七个分支的数字 IO 对照、实际程序回归和
固定输出 pad 修正见 [迁移记录](../backend/ecc/reports/io_migration.json)及
[修正验收](../backend/ecc/reports/fixed_output_validation.json)。当前主后端为
[ECC](../backend/ecc/README.md)，按源、工具、PDK、约束和产物摘要独立验收；
原生阶段完成、零 DRC 或导出签核包均不能单独证明满足流片要求。
旧 N55/H7CR 物理通过结论不能沿用到 CDG/9T，旧统一验收入口也不替代 ECC 验收。

## 外设接入版本验收

当前 SoC 包含 I²C、PLIC、GPIO/PINMUX、通用 Timer、四路 PWM、WDG 和复位管理。新增 IP 均先独立完成模型、负控、
原版缺陷复现、RTL/映射等价及七角 PPA，再接入整机；入口为
`python3 sim/rv32/ip_acceptance.py --ip wdg`，范围见 [WDG 接入](WDG_INTEGRATION.md)。
该入口要求各 IP 及实际 MMIO、外设控制证明、整机频率矩阵、网表和多角 STA 证据均与
当前源一致。CPU RTL 未变，不重新声称完成历史 CPU 全证明链。
该版本带 N55 IO 仅验收 TT，GPIO 原始电气检查无违例，见 [历史 pad 时序](GPIO_PAD_TIMING.md)。
后面的硬件基线和仓库整理记录对应各自版本。

## 已验收硬件基线

v0.1.0-rv32imc-dev 对应的原始开发验收为 PASS_DEVELOPMENT。此次 Git 与配置整理
保持硬件源、固件和模型不变，但修改了脚本；以下是该硬件版本的既有结果，
不宣称已经在新脚本上重复完成全部历史证明。

| 范围 | 检查内容与边界 |
|---|---|
| 指令与系统行为 | Spike 差分、ACT4/Sail 配置内测试，RTL 与映射网表对照 |
| 基础 RVFI | 62 项整数/压缩指令检查是固定深度 BMC，不是无界证明 |
| M 扩展 | 八条指令结果通过实际 Booth/SRT 分层数学与整核退休组合证明 |
| CSR 与机器控制 | 实际核归纳检查 CSR 退休语义及 184 条机器控制性质 |
| Flash | 原厂 N25Q、独立引脚模型、复位/负向测试与采样性质证明 |
| UART | 40 种帧格式、FIFO、错误/中断、复位、大小端与映射等价 |
| SRAM | 原厂四态模型与独立字节数组比较，字节写、背压和复位 |
| SoC | Flash 启动、SRAM、乘除、中断、UART 收发/退出，含原厂 SRAM 与 IO 包装 |
| 时序 | CX55 多角 Yosys/OpenSTA 预布局评估，尚无真实布线寄生和 CTS |

配置和详细性质见 [核](../ip/rv32_core/README.md)、[形式验证](../ip/rv32_core/formal/README.md)、
[RVFI](../ip/rv32_core/rvfi/README.md)、[SoC](../sim/rv32/README.md)、
[UART](../ip/uart/VALIDATION.md)、[通用 Flash](../ip/spi_flash/VALIDATION.md)。
官方选集通过不等于取得官方认证；零延迟网表回归也不等于 SDF/物理签核。

## 仓库整理复测

本次只调整版本组织、文档和工具/PDK 寻址。复测在重新检出的目录进行，隔离既有
build 证据；检查首版本独立构建、当前 SoC 回归、脚本环境解析、文档链接和 filelist。
已完成的复测如下。原完整验收产物保持原样，不改写为新 PASS。

| 本次复测 | 结果 |
|---|---|
| 首版本独立构建 | hello、完整控制台、11 项 SoC 正/负向用例及 lint 通过 |
| 当前 RV32 SoC | RTL 的 Flash 6/7 ns、原厂 SRAM 模型、九 IO 包装及 lint 通过 |
| SRAM 四态模型 | 41,833 次请求，41,817 次响应，16 次复位中止通过 |
| Flash 采样形式 | 归纳证明通过；两项覆盖与故意错误反例经原始见证回放 |
| CX55 UART 综合/STA | 七角、3.333 ns 周期，setup/hold 为正且无 slew 违例 |
| 脚本与配置 | 64 个共享配置导入检查通过；环境覆盖和缺失服务错误检查通过 |
| 历史与硬件 | 26 次已有开发提交保留顺序，4,412 份硬件文件快照逐项相同 |
| Git 内容 | 全历史本地路径扫描、Python 语法、Markdown 链接与当前 filelist 检查通过 |

以上检查在重新创建的检出目录执行，不依赖原目录 build 产物。原厂源码哈希清单
全部匹配。当前整理没有重跑完整 M/CSR/机器控制证明链，也没有完成物理签核。
CX55 UART STA 是路径配置的流程复测，不能替代整核/整 SoC 的重新签核。

## 重新生成完整验收

按 [环境配置](SETUP.md) 固定依赖，执行各 IP/核文档的测试与证明，再执行 SoC
综合、STA、网表、频率矩阵和对应审计，最后运行统一入口。缺失、超时、哈希变化
或负向测试未检出均不能视作通过。对版本标签的定位见 [版本说明](VERSIONS.md)。
