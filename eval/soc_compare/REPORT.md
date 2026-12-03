# SoC配置验证记录

> 本文适用于简单核演示/外设评估配置，数值属于对应硬件版本的参考结果。
> RV32 主线的配置和复测边界见 [验证说明](../../docs/VERIFICATION.md)。


每个配置使用同一简单CPU和APB适配器，无RAM、cache或MemBridge。
接口和运行方式见 [README.md](README.md)。本文件按配置记录已验证参数。

## 评估条件

使用CX55 H7CR、Yosys和OpenSTA。TT映射目标10ns，七角检查，setup/hold不确定度
0.20/0.10ns，输出负载50fF，max transition 0.75ns。面积包含输出驱动和hold缓冲。
综合约束使用理想时钟；STA传播映射时钟单元。无CTS、SPEF、PAD、SI或OCV。
频率通过点属于当前网表和约束的预布局筛查，不能作为流片保证。

## old_ip外设配置

`all_oldip`：原old_ip UART和原old_ip SPI/Flash。

保守配置SYS50MHz/SCK25MHz、UART DIV=27。50MHz最差setup为+2.6278ns。
100MHz最差setup为-0.3722ns，不通过；关键路径为MISO到SPI接收寄存器。
映射读使用0x03，当前N25Q模型SCK上限54MHz；功能仿真通过不代表STA通过。

| 参数 | 当前记录 |
|---|---:|
| Liberty cell area | 29082.20 |
| 单元数 | 14121 |
| 最差hold | +0.0500 ns |
| 七角时序通过点 | 88.89 MHz |
| 相邻失败点 | 88.97 MHz |
| hello完成采样 | 97195 SYS周期 |
| RTL和门级验收用例 | 24 |

原始数据、综合网表和端点审计位于 `build/all_oldip/`。

## spi_fast配置

`baseline`：原old_ip UART和spi_fast。

推荐SYS100MHz、映射读SCK50MHz、UART DIV=54，约115741 baud。
100MHz最差setup为+2.4117ns。

| 参数 | 当前记录 |
|---|---:|
| Liberty cell area | 25076.80 |
| 单元数 | 12184 |
| 最差hold | +0.0500 ns |
| 七角时序通过点 | 131.75 MHz |
| 相邻失败点 | 131.93 MHz |
| hello完成采样 | 96107 SYS周期 |
| RTL和门级验收用例 | 22 |

原始数据、综合网表和端点审计位于 `build/baseline/`。

## uart_opt配置

`uart_opt`：uart_opt_uart_apb和spi_fast。

推荐SYS100MHz、映射读SCK50MHz、UART DIV=54，约115741 baud。
100MHz最差setup为+2.1023ns。

| 参数 | 当前记录 |
|---|---:|
| Liberty cell area | 25392.64 |
| 单元数 | 12262 |
| 最差hold | +0.0500 ns |
| 七角时序通过点 | 126.58 MHz |
| 相邻失败点 | 126.74 MHz |
| hello完成采样 | 96107 SYS周期 |
| RTL和门级验收用例 | 22 |

原始数据、综合网表和端点审计位于 `build/uart_opt/`。

## 通用Flash配置

`general`：uart_opt_uart_apb和spi_flash_ip。

推荐SYS100MHz、映射读SCK50MHz、UART DIV=54，约115741 baud。
100MHz最差setup为+1.8455ns。
命令DIV=1，SCK25MHz。CSR位于0x10000100..0x100001ff，仅接受对齐LW/SW。
默认READ_CFG=0x00080B05、TIMING=0x00080100。外部SDC适用于Mode0/MSB first。
125MHz最差setup为-0.1545ns，不通过。

| 参数 | 当前记录 |
|---|---:|
| Liberty cell area | 38471.16 |
| 单元数 | 18828 |
| 最差hold | +0.0501 ns |
| 七角时序通过点 | 122.55 MHz |
| 相邻失败点 | 122.70 MHz |
| hello完成采样 | 96378 SYS周期 |
| RTL和门级验收用例 | 28 |

原始数据、综合网表和端点审计位于 `build/general/`。

## 功能验收与证明范围

CPU实际执行Flash程序，检查完整串口输出、修改Flash数据、UART寄存器、外部接收、
内部回环、传输中复位，以及错误输出、地址、超时和缺失镜像。general配置检查Flash
CSR读写、宽度和保留地址；all_oldip配置另检查0x03超速拒绝。RTL和门级周期及输出一致。
兼容性回归统一使用UART DIV=54；SYS50MHz时约57870 baud。门级为功能模型，无SDF。

逐连接检查和Liberty SAT证明覆盖输出/hold缓冲及同功能驱动单元替换。

- old_ip外设配置的整机顺序等价状态：NOT_ATTEMPTED。
- spi_fast配置的整机顺序等价状态：NOT_PROVEN。
- uart_opt配置的整机顺序等价状态：NOT_PROVEN。
- 通用Flash配置的整机顺序等价状态：NOT_PROVEN。

NOT_PROVEN或NOT_ATTEMPTED均不计为已完成证明。独立UART及通用Flash的完整模型
覆盖和映射等价见各IP的VALIDATION.md；现有结果经源文件和产物哈希审计。

## 约束与系统边界

reset保持CPU同步复位及外设recovery/removal检查，要求外部提供干净同步信号。
UART只有异步输入到首级D为false-path；同步级间正常检查。常量D和生成时钟输出
由端点审计单独识别，不允许遗漏动态数据路径。约50ps hold余量须在CTS/布线后复核。
spi_fast与general的有效采样边沿、CS行为按各自RTL建模；old_ip单独使用上升沿
生成SCK和单周期MISO约束。general的两条归属选择到MOSI路径仅在CS空闲时变化，
选择到CS及内部状态路径仍检查。

顶层只引出CS0，UART/Flash IRQ未接CPU。general具有完整命令引擎，但系统没有RAM，
不能在同一Flash执行代码时占用它发编程/擦除命令；此用法需要独立执行存储器。
其余配置只开放Flash映射读和UART，不开放通用SPI CSR。

完整输入哈希、原始用例、时序和独立IP验收引用见 `build/manifest.json`。
