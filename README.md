# minidemo

可综合的最小 Flash 启动 SoC。默认集成为 `ysyx_25010028` CPU、`ip/uart` 中的
`uart_opt_uart_apb` 和 `spi_fast` 只读控制器，无 MemBridge、AXI、cache、片上 RAM 或 Boot ROM。
CPU 从 `0x30000000` 取指，程序和字符串通过 SPI 引脚读取。默认运行串口控制台，
支持帮助、系统信息、回显、Flash页查看和自检；另保留hello示例。

芯片信号顶层为 [rtl/asic_top.sv](rtl/asic_top.sv)，包含9个CX55 N55 IO cell及外部复位同步释放。
芯片filelist为 [rtl/filelist.f](rtl/filelist.f)，内部逻辑核filelist为 `rtl/core.f`。
运行 `make asic-console` 使用带IO控制台，`make asic-test` 执行IO集成验收。
接口、原厂模型及物理交接范围见 [芯片顶层说明](rtl/ASIC.md)。

## RV32 开发目标

新增处理器和 SoC 使用独立目标，默认控制台目标仍对应上面的基础 SoC。
处理器为 RV32IMC_Zicsr_Zifencei、M 模式、Booth-Wallace 乘法和 Radix-4 SRT 除法。
包含 64 KiB CX55 SRAM、优化 UART、`ip/spi_fast` 读取器、机器定时器和中断。
Flash 采用经过独立原厂模型回归与采样边沿形式检查的实现，见 [IP 说明](ip/spi_fast/README.md)。

```sh
make rv32-test rv32-vendor-test rv32-chip-test
make rv32-timer-test rv32-timer-gate-test rv32-peripheral-formal
make rv32-flash-test rv32-flash-formal rv32-flash-audit
make -C ip/rv32_core core-test arch-test
make -C ip/rv32_core core-gate-test muldiv-gate-test
python3 sim/rv32/soc_synth.py
python3 sim/rv32/soc_close.py
python3 sim/rv32/soc_gate.py
python3 sim/rv32/chip_synth.py
python3 sim/rv32/chip_close.py
```

逻辑 filelist 为 `rtl/rv32_soc.f`，九个 N55 IO Cell 的芯片 filelist 为
`rtl/rv32_chip.f`，综合顶层分别是 `rv32_soc` / `rv32_asic_top`。
SRAM/IO 仿真模型需单独加载，不能作为综合 RTL。
参考模型与官方架构测试的首次工具安装见 [核说明](ip/rv32_core/README.md)，
地址映射、验证范围及流片阶段见 [实施计划](docs/RV32_PLAN.md)。
当前后端输入和签核边界见 [RV32 后端交接](backend/rv32/README.md)。
设计配置、严格验收入口、推荐主频及外部签核依赖集中在
[RV32 开发交接](docs/RV32_HANDOFF.md)。
上传开发历史、维护分支和发布标签见 [Git 维护流程](docs/GIT_WORKFLOW.md)。
RV32 整机固件以 `-march=rv32imc` 编译，在 SRAM 中执行，包含八条 M 指令的
独立预期值检查、除零/溢出边界、CRC、外设和中断；RTL 与网表使用同一镜像。

## 运行

需要 Verilator、C++17 编译器、GNU Make、Python 3 和支持 RV32E 的 RISC-V
GCC/binutils。交叉编译器可通过 `CROSS_COMPILE` 指定。

```sh
make run
make console UART_DIV=864 CONSOLE_HALF_PS=5000
make console-demo
make console-test
make hello
make hello SPI_VARIANT=legacy
make lint
make test
make soc-test
make trace
```

`make run` 默认启动交互终端，主提示符输入q/Q退出，Ctrl-]可强制退出。默认SYS50MHz/SPI25MHz，UART每位432个SYS周期，
DLL=27、DLM=0，约115741 baud。第二条命令使用推荐的SYS100MHz/SPI50MHz，DLL=54。
控制台命令、输入节奏及固件说明见 [控制台说明](sw/CONSOLE.md)。
`UART_DIV` 表示每位系统周期数，必须是16的正整数倍，最大1048560。
`SPI_VARIANT=legacy` 选择原old_ip SPI/Flash，UART仍为优化版；保守推荐SYS50MHz/SPI25MHz。

控制台镜像为 `build/console.bin`，仿真器为 `build/console_obj_fast/Vminidemo`。
hello仿真器位于 `build/obj_dir_fast/Vminidemo` 或 `build/obj_dir_legacy/Vminidemo`。
`--flash` 指定镜像，`--trace` 指定VCD，`--expect` 指定不含换行的期望字符串，
`--max-cycles` 设置超时。成功返回0，协议、数据、停止位、总线或超时错误返回非零。
完整输出后继续观察12个位周期，以检测额外字符。

## 接口与地址

内部逻辑顶层为 [rtl/minidemo.sv](rtl/minidemo.sv)，端口包括clk、reset、UART RX/TX、
SPI CS/SCK/MOSI/MISO和fault。只连接CS0，外设IRQ未接入CPU。

| 地址 | 用途 | 访问 |
|---|---|---|
| 0x30000000..0x30ffffff | Flash映射读 | IFU取指；LSU LBU或对齐LW；禁止写入 |
| 0x10000000..0x10000007 | UART字节寄存器 | LBU/SB |

CPU使用单周期请求脉冲。顶层锁存地址和数据，执行APB SETUP/ACCESS，等待PREADY，
再返回单周期响应；最多一个事务在途。非法地址、宽度、对齐或请求置位fault。

`spi_fast` 使用Mode0、MSB first、0x0B、24位地址、8个dummy clocks，SCK=PCLK/2。
连续+4地址保持CS，每个字仍实际接收32个串行数据位。Flash必须已上电可读，
器件dummy配置须匹配，HOLD/WP保持非激活；控制器不执行Flash配置初始化。
`legacy` 使用0x03逐字读取。两个集成配置均不开放通用SPI命令CSR。

UART寄存器按字节偏移0..7访问。DLAB选择DLL/DLM；其余为RBR/THR、IER、IIR/FCR、
LCR、MCR、LSR、MSR、SCR。MCR读回为0。TX/RX FIFO各16字节；控制台轮询状态发送。
THR写完成不代表串行发送完成。

CPU有16个通用寄存器，支持ADDI、JALR、LW、SW、ADD、LUI、SB、LBU、CSRRS、CSRRW，
不支持完整RV32E指令集。固件仅使用支持的子集，无栈、无可写全局变量、无指令转换层。
[sw/hello.S](sw/hello.S)和[sw/link.ld](sw/link.ld)分别定义程序与Flash布局。

## 独立IP与实现配置

- [通用单线SPI Flash IP](ip/spi_flash/README.md)：可配置映射读、全双工命令和软件驱动。
- [UART IP](ip/uart/README.md)：APB UART、IRQ和可选modem接口。
- [SoC配置](eval/soc_compare/README.md)：可复现的外设集成配置及各配置适用条件。
- [整机约束](backend/REPORT.md)：默认SoC的综合、STA约束和验证结果。
- [导入RTL来源](rtl/vendor/README.md)：源文件与SHA-256清单。

## 验证范围

`make test` 检查导入文件哈希、启动输出、Flash数据变化和失败路径；它是集成回归。
`make soc-test` 使用默认顶层运行UART寄存器、外部接收、回环及传输中复位等整机回归。
运行 `python3 backend/evaluate.py` 后，`make soc-gate-test` 对当前CX55网表执行相同检查。
`make acceptance-test` 运行spi_fast的严格引脚模型、N25Q模型、复位、映射等价、
SDF包络、STA及默认控制台RTL/门级回归，范围见[spi_fast验收说明](sim/acceptance/REPORT.md)
和[控制台说明](sw/CONSOLE.md)。
独立IP的完整回归和结果分别见其VALIDATION.md。

Verilator使用 `--no-timing`，不模拟原IP的赋值延迟；已审核告警按文件列在
[sim/vendor.vlt](sim/vendor.vlt)。厂商模型来源及其时序封装见
[N25Q模型说明](sim/vendor/n25q/README.md)。门级功能检查、STA及SDF实验的覆盖范围
分别记录，均不等同于CTS、布局布线寄生或实板签核。

默认SoC的reset须由外部提供干净、相对SYS同步的信号，并满足SDC约定。
spi_fast在复位期间要求PCLK持续运行，按时钟边沿停止串行输出并执行恢复等待。
