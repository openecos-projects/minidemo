# spi_fast 配置与验收

> 本文适用于简单核演示/外设评估配置，数值属于对应硬件版本的参考结果。
> RV32 主线的配置和复测边界见 [验证说明](../../docs/VERIFICATION.md)。


RTL为 `rtl/spi_fast/spi_flash.v`。这是APB映射只读控制器，最多一个事务在途，
不提供命令CSR、编程、擦除或内部地址保护。顶层负责窗口、访问类型和对齐检查。
默认SoC使用SYS100MHz/SPI50MHz作为后端评估目标。
UART使用 `ip/uart` 的 `uart_opt_uart_apb`。

## 配置与行为

| 参数 | 当前配置 |
|---|---|
| 串行接口 | 单线SDR，Mode0，MSB first |
| 命令、地址、dummy | 0x0B、24bit、8clocks |
| 时钟 | SCK=PCLK/2，无可编程分频CSR |
| Flash窗口 | 0x30000000..0x30ffffff，由SoC顶层检查 |
| 片选 | 使用CS0，CS1保持高 |
| 连续读取 | 下一个地址+4时保持CS，空闲暂停SCK；无cache |
| 跳转CS高间隔 | 5 PCLK |
| 复位恢复 | 八个PCLK上升沿的恢复窗口，PCLK持续运行 |

Flash须已上电可读且dummy配置匹配，HOLD/WP非激活。主机等待期间保持APB请求，
复位可取消事务。复位异步捕获，串行引脚按PCLK边沿安全停止，高脉冲结束后释放CS。

## 性能与实现

| 指标 | 当前结果 |
|---|---:|
| 稳态首次读 | 146 PCLK/字 |
| 复位释放后立即首次读 | 154 PCLK/字 |
| 连续读 | 65 PCLK/字 |
| 跳转读 | 151 PCLK/字 |
| SYS100/SPI50连续吞吐 | 6.1538 MB/s |
| CX55 Liberty cell area | 1819.72 |
| 单元数 | 866 |

时间包含APB SETUP/ACCESS，不含CPU、仲裁和软件开销；面积不是布图面积。
单线SDR串行下限为32 SCK/字。独立控制器在七角下通过SPI90MHz板级预算检查、
SPI108MHz器件模型预算检查；这些频率不能直接作为整机SYS180/216MHz的依据。

```sh
make hello SPI_VARIANT=fast UART_DIV=864 SIM_ARGS='--half-period-ps 5000'
make acceptance-test
```

第一条从minidemo根目录按SYS100MHz运行，UART每位864周期，DLL=54，约115741 baud。

## 验证结果

| 检查 | 已完成范围 |
|---|---|
| 严格功能和任意相位复位 | 14个正向、6个负向场景；65,222次读取、20,992次复位、19,136次取消 |
| N25Q回归 | 31,132次读取、1,600次安全低相位复位、4类故障注入 |
| 七角SDF延迟包络 | SYS100/SPI50下14个场景；28,805次读取、9,184次复位 |
| 技术映射等价 | 189点通过 |
| 缓冲恒等变换等价 | 4363点通过 |
| 有界启动/复位性质 | 64个半PCLK步通过，高相位中止cover可达 |
| 默认整机OpenSTA | 七角×两份SDC通过，setup +2.1023ns、hold +0.0500ns，电气违例0 |
| 默认SoC整机回归 | RTL与CX55功能网表各11项；启动、寄存器、接收、回环、复位及错误路径，输出与周期一致 |
| Verilator | 20项频率/延迟检查、集成回归及lint通过 |

引脚模型检查命令、地址、数据、CS/MOSI时序和SCK频率。ECOS导入的N25Q模型
外加严格MISO封装：1ns前保持旧值，1..5ns为X，5ns后有效，fast-read最高108MHz。
模型来源及边界见 [N25Q说明](../vendor/n25q/README.md)。正向测试任何厂商或
检查器WARNING/ERROR/VIOLATION均判失败，复位期间仍检查引脚时序。

覆盖00/FF/55/AA、walking位模式、地址散列、1100字连续读、随机/重复/反向地址、
长空闲、跨页/4KiB/24bit回绕。APB scoreboard检查握手、等待期稳定、数据、
每次响应对应新的32位串行数据、超时及复位取消。负例覆盖opcode、MISO延迟、
MOSI setup、等待期地址、提前ready和SPI频率。

复位扫描为164个事务周期偏移×8个相位×4个脉宽；RTL/门级各覆盖SPI50/108MHz。
全部7个状态和SCK高低相位均覆盖，释放后首个合法SETUP立即请求并连续读两字。
使用独立镜像快照并校验哈希。

## 证明和物理范围

SDF由OpenSTA/CX55库产生，使用厂商specify/UDP单元模型，检查非零clock-to-pin延迟。
Icarus不支持完整条件SDF和单元timing checks；条件弧被合并为pin-to-pin延迟包络，
TIMINGCHECK由STA检查。它不是实际布线后的min/max SDF签核。

映射等价信任Yosys前端、通用综合及库布尔函数。64步性质检查仅覆盖启动/复位，
未完成无限周期协议正确性或活性证明。物理复位脉宽仍须满足库限制；SPI任意相位
复位覆盖不代表CPU/UART整机可使用任意异步复位。默认SoC要求干净、同步的外部reset。
无IO PAD、CTS、SPEF、SI、OCV或实板验收；器件、模式或负载变化须重新评估。

## 证据与复现

RTL SHA-256：`0baff4ea84e403f706a35e4172a579f0086735745fa3f5826caf617b63b8e112`；SPI网表SHA-256：`c046d4db86938781e50f97a576264f2091030b33f8b6e1b53fbfc641c77bf9ea`。
默认SoC网表SHA-256：`d4aff01b30dfa94d69ffa9399e7b71aa755328a81e47c19f558ff13777d39c7d`。
原始日志、镜像、命令和哈希在 `build/flash_acceptance/`；
`python3 sim/acceptance/report.py` 校验现有证据并生成本文，输入不一致时拒绝出具报告。
