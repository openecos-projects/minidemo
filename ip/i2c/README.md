# ECOS I²C 主控制器

可综合、单 PCLK 域、APB4 寄存器接口的 I²C 主控制器。来源是
`ECOS_SoC2609/new_ip/i2c`，第三方源码及 AT24C04 模型位于 [vendor](vendor/README.md)。
实现位于 `rtl/`，顶层 `ecos_i2c`，不依赖外部 APB interface 或通用寄存器模块。
`files.f` 相对本目录；SoC 集成列表位于 `rtl/rv32_soc.f`，路径相对仓库根目录。

支持 START/重复 START/STOP、逐字节读写、ACK/NACK、时钟延展、
仲裁丢失检测、BUSY/TIP/IF 状态、使能/中断、16 位分频和输入同步/滤波。
未增加 FIFO、DMA、从机模式或自动事务队列。参考实现用于时钟采样行为的等价检查；完整 I²C 标准及任意多主组合不在认证范围内。

## 接口与寄存器

`apb4_presetn` 为异步低有效复位，系统须同步释放。APB 的 PREADY 恒为 1、PSLVERR 恒为 0。
IP 使用 PADDR[5:2] 译码，忽略 PSTRB/PPROT 及其余地址位；低地址位也不用于对齐检查。
系统集成必须自行限制访问范围和访问宽度。

| 偏移 | 寄存器 | 位定义及语义 |
|---|---|---|
| 0x00 | CTRL | [7] EN、[6] IEN；其余位可写回读出；复位为 0 |
| 0x04 | PSCR | [15:0] 分频，复位 0xffff；空闲且关闭 EN 时配置 |
| 0x08 | TXR | [7:0] 待发送字节；复位为 0 |
| 0x0c | RXR | [7:0] 接收字节，只读 |
| 0x10 | CMD | [7] STA、[6] STO、[5] RD、[4] WR、[3] ACK、[0] IACK；读为 0 |
| 0x14 | SR | [7] RXACK、[6] BUSY、[5] AL、[1] TIP、[0] IF；只读 |

未实现地址读为 0、写无作用。寄存器宽度之外的写入位被丢弃。
RXACK=0 表示收到 ACK；读命令 ACK=0 发 ACK，ACK=1 发 NACK。
IF=1 表示完成/仲裁事件待应答；外部 IRQ 是 IF 与 IEN 的寄存结果。
ACK/IF 的软件判断以本表和接口验证为准。

写 CMD 需要 EN=1；完成或仲裁丢失与软件写同时发生时，自动清除命令优先。
IACK 不是无条件下一拍清除的脉冲位：下一条命令应显式写入
所需控制位。查询完成时使用 IF=1 且 TIP=0；IF 和 TIP 的更新有一拍差异。
执行完带 STOP 的命令后，需要再次启动时应等待 BUSY 清除。

`i2c_scl_o/i2c_sda_o` 恒为 0；`*_dir_o=1` 表示释放线路，0 表示拉低。
输入端必须接回实际线路，以检测从机延展和总线争用。芯片接入使用
`rtl/i2c_pad.sv`：N55 原生 OD=1、OE=IE=1、Schmitt 输入，外部上拉，禁止推挽拉高。

## 时钟配置

名义速率为 `PCLK / (5 × (PSCR + 1))`。建议按
`PSCR = ceil(PCLK / (5 × 目标最高 SCL)) - 1` 计算；同步、滤波、延展和软件间隔
会进一步降低实际吞吐。频率高于器件/板级允许范围时，不能仅靠该公式判定合格。

| PCLK | PSCR | 名义速率 | 独立引脚模型测得最短周期对应速率 |
|---|---:|---:|---:|
| 125 MHz | 249 | 100 kHz | 约 94.5 kHz |
| 125 MHz | 62 | 396.8 kHz | 约 372.0 kHz |
| 125 MHz | 24 | 1 MHz | 约 919.1 kHz |

实测列使用零上升延迟、无时钟延展的模型，只描述连续位时钟，不包含软件字节间隔。
PSCR=62、额外上升延迟 100 ns 时，最短周期为 2.816 µs，约 355.1 kHz。
推荐 PCLK 125 MHz、PSCR=62；100 MHz 时面向最高 400 kHz 可取 PSCR=49。
1 MHz 档只作为支持 Fast-mode Plus 的目标器件和板级网络的候选。
SoC 演示固件固定 PSCR=124，在 SYS 100/125 MHz 下名义速率为 160/200 kHz。

## 实现与评估

实现使用分组读译码、内联寄存器和分频/滤波计数器零状态预计算。字节状态机、位状态机、
分频和 APB 响应按接口契约运行；预计算覆盖重装、禁止、延展和同步条件。
CX55 七角、最小 hold 裕量 25 ps 的预布局结果为 878 cells、2273.60 µm²，
setup 推导周期 2.6438 ns，实际扫频通过点 2.65 ns。关键路径在位状态机控制逻辑。
这些数据不含实际 CTS 和布线寄生，不能作为 SoC 主频承诺。

## 复现与验收

从仓库根目录执行，工具和 CX55 库配置见 [环境说明](../../docs/SETUP.md)：

```sh
make -C ip/i2c test        # 独立协议、负向、AT24、四态 IO、实际 MMIO
make -C ip/i2c formal      # 参考实现与目标实现逐周期等价
make -C ip/i2c evaluate    # 两版相同流程，七角 hold/电气修复和扫频
make -C ip/i2c gate        # 修复网表等价与完整协议回归
python3 ip/i2c/sim/audit.py
# 或顺序重跑上述全部步骤：
make -C ip/i2c acceptance
```

产物位于 `build/i2c/`，不提交 Git。验收绑定目标 RTL、参考实现、模型、二进制、
修复网表、Liberty、约束和日志摘要。验证范围见 [验收说明](VALIDATION.md)，
SoC 接入及评估见 集成说明 (introduced with the corresponding integration)。
