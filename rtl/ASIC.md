# minidemo 芯片顶层

[asic_top.sv](asic_top.sv) 是带CX55 N55 IO的芯片信号顶层，内部实例为 `u_soc: minidemo`，
CPU、优化UART和spi_fast组成内部SoC。[filelist.f](filelist.f) 用于芯片综合，顶层选择 `asic_top`；
[core.f](core.f) 用于独立逻辑核，顶层选择 `minidemo`。路径相对minidemo根目录，源码按SystemVerilog读取。

顶层含9个P65_1233_PBMUX：4个输入、5个输出；宏实例名和信号映射见 [pad_map.csv](pad_map.csv)。
输出采用DS1:DS0=1:0、8mA推挽，关闭上下拉。外部提供连续系统时钟，SPI SCK=SYS/2；
复位为高有效，经过施密特输入和两级异步置位、同步释放寄存器。
外部复位释放后两个SYS上升沿同步链清零，内部逻辑随后按各自复位时序启动。
复位期间必须持续供给时钟，以便spi_fast安全停止SCK并撤销片选。
上电时须主动施加复位；建议保持至少4个SYS周期，并等待外部Flash上电就绪再释放。
Flash HOLD/WP在板级保持非激活，UART RX空闲保持高电平。

## 仿真

```sh
make asic-test       # 四态IO检查、真实IO整机启动、结构检查、hello和控制台回归
make asic-console    # 带IO顶层的交互控制台；q/Q退出
```

默认仿真SYS50MHz/SPI25MHz、UART_DIV=432。`make asic-console UART_DIV=864 CONSOLE_HALF_PS=5000`
可运行SYS100MHz/SPI50MHz的功能仿真；功能模型不代表IO实际时序已满足该频率。
原 `make run` 仍运行内部逻辑核。

完整原厂模型入口为 `sim/asic/filelist.f`；Verilator入口为 `sim/asic/verilator.f`。
filelist中的相对路径均以项目根目录解释；验收脚本会展开嵌套filelist，适配Icarus的路径规则。
Icarus 11还要求原CPU的PC参数声明显式写parameter；脚本只在build内生成补上该关键字的副本，
项目CPU源文件不变。可通过IVERILOG/VVP指定工具，CX55_IO_LIB指定结构检查使用的IO Liberty。

验收结果为 `build/asic/validation.json`，包含源文件和日志哈希。
检查内容：64项四态pad等价、原模型整机启动和两类传输中复位、20种相位的短复位脉冲、
6项hello集成用例、9项控制台用例，以及综合后9个真实N55 IO宏及其全部方向/配置连接。
两套IO模型的整机输出逐事件对比；完整控制台由独立Python串口期望模型检查。

## 后端交接范围

此顶层已具备真实信号pad实例，可作为芯片实现入口。电源pad、POC/ESD单元、corner/filler、
供电环和封装位置由后端根据IO库及封装规划插入；这些物理单元未在本信号RTL中虚构实例。
实际流片仍需完成该部分物理实现、CTS、寄生提取及DRC/LVS/时序签核。

已有 `backend/constraints/*.sdc` 及面积/时序报告针对内部 `minidemo`，不覆盖新增IO和复位同步链。
芯片约束须计入时钟输入pad、SPI输出pad和MISO输入pad延迟及板级负载；
外部异步复位例外只能作用于两级同步链的异步置位端，不能屏蔽同步链释放后的内部复位路径。
不要把内部核的100MHz预布局结果视为带IO芯片签核结果。
