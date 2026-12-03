# minidemo — 初始 old_ip 版本

可独立运行的最小 Flash 启动 SoC：`ysyx_25010028` CPU、原版 `old_ip/uart`
和原版 `old_ip/spi`。CPU 和两个 IP 均逐字节保留 ECOS_SoC1 的内容。
顶层使用简单请求接口连接 APB，无 MemBridge、cache、片上 RAM 或 Boot ROM。

本目录包含 RTL、软件和 Verilator 仿真；不包含后端流程和约束。
所有工程文件均在本目录内，构建不依赖其他工程 的源码或构建产物。

## 运行

需要 Verilator、C++17 编译器、GNU Make、Python 3，以及支持 RV32E 的
RISC-V GCC/binutils。可用 `CROSS_COMPILE` 指定交叉编译器前缀。
在本目录执行：

```sh
make run             # 交互式控制台，q/Q 退出
make console-demo    # 自动演示
make hello           # 输出 hello ecos
make lint
make test            # 原文件哈希及 hello 集成回归
make soc-test        # CPU/MMIO、收发、复位和失败路径
make console-test    # 完整控制台回归
make trace           # hello 的 VCD 波形
```

默认仿真 SYS=50 MHz、SPI=25 MHz，UART 为 8N1、DLL=27、DLM=0，约115741 baud。
`UART_DIV=432` 表示每位系统周期数，须为16的正整数倍。
控制台镜像是 `build/console.bin`，hello 镜像是 `build/hello.bin`；均从 Flash 偏移0加载。
`make clean` 只删除本目录的 `build/`。

## 文件与接口

- [rtl/filelist.f](rtl/filelist.f)：项目文件列表，路径相对此目录，按 SystemVerilog 读取。
- [rtl/minidemo.sv](rtl/minidemo.sv)：顶层 `minidemo`，端口为时钟、复位、UART、SPI和fault。
- [rtl/vendor](rtl/vendor/README.md)：CPU和原版IP，附SHA-256清单。
- [sw](sw/CONSOLE.md)：hello与控制台源码、链接脚本、常量生成器和指令检查脚本。
- `sim/`：引脚级Flash模型、UART驱动与解码、交互终端和回归脚本。

原版 `uart_apb.v` 已通过 include 引入其内部模块，filelist 不重复列入这些模块。
Flash接口只连接CS0，IRQ未接入CPU；UART modem输入在原版封装内固定。

| 地址 | 功能 | CPU访问 |
|---|---|---|
| 0x30000000..0x30ffffff | Flash映射读 | 取指、LBU、对齐LW |
| 0x10000000..0x10000007 | UART寄存器 | LBU、SB |

Flash映射读使用Mode0、MSB first、`0x03`、24位地址，每次读取一个32位字，
SCK为SYS/2。本SoC没有开放通用SPI命令CSR或Flash写入窗口。
顶层锁存CPU请求，执行APB SETUP/ACCESS，等待PREADY后返回响应；非法访问置位fault。

CPU只有16个通用寄存器，支持ADDI、JALR、LW、SW、ADD、LUI、SB、LBU、CSRRS、CSRRW，
并非完整RV32E实现。软件仅使用支持的指令，无栈和可写全局变量，不使用指令转换层。

## 验证

`make lint` 直接读取交付的filelist。`make test` 检查原文件哈希、启动输出、
修改Flash数据、输出不匹配、非法地址、超时和缺失镜像。
`make soc-test` 另检查UART寄存器、外部接收、内部回环、传输中复位，
以及Flash模型对超频的拒绝；结果位于 `build/soc_tests/rtl/results.json`。
`make console-test` 检查全部命令、16个数据页、自检、异常输入及退出后复位重启；
结果位于 `build/console_tests/rtl_432_10000/results.json`。

仿真通过SPI和UART引脚交互。Flash模型检查命令、地址、数据、CS/SCK/MOSI时序及完整传输，
并按命令限制读取频率；只在外部reset有效时允许取消当前读。
Verilator使用 `--no-timing`，忽略原IP的赋值延迟；经审核的原版告警见 `sim/vendor.vlt`。
这些检查属于RTL功能集成验证。
