# ECOS mini console

默认SoC（优化UART和spi_fast）从Flash执行的串口控制台。无RAM、无栈，
UART使用8N1；默认SYS50MHz、SPI25MHz、UART DIV=27，约115741 baud。

## 运行

从minidemo根目录执行：

```sh
make run
make console-demo
make console-test
make console-gate-test
```

`make run`/`make console`打开交互仿真终端。按单字符命令即可，不要求回车；
在主提示符输入q或Q正常退出；Ctrl-]或Ctrl-C可强制退出仿真。`console-demo`自动演示菜单、回显、页查看和自检，
执行结束后退出。镜像为 `build/console.bin`，可直接放在实际Flash偏移0。
`make hello`运行原hello示例，`make test`仍检查hello集成回归。

100MHz配置：

```sh
make console UART_DIV=864 CONSOLE_HALF_PS=5000
make console-test UART_DIV=864 CONSOLE_HALF_PS=5000
make console-gate-test UART_DIV=864 CONSOLE_HALF_PS=5000
```

该配置SPI50MHz、UART DIV=54，约115741 baud。门级入口要求已有匹配当前RTL的
`backend/out/repaired/minidemo.v` 和CX55功能模型，并检查后端输入哈希。
需要重新生成网表时运行 `python3 backend/evaluate.py`。

## 命令

| 命令 | 行为 |
|---|---|
| h / H | 显示帮助 |
| i / I | 显示CPU、UART分频、Flash窗口和演示数据位置 |
| e / E | 回显接收到的字节；ESC退出，ESC自身不回显 |
| d / D | 提示输入一个十六进制页号0–F，输出256字节的十六进制和ASCII |
| t / T | 执行UART SCR读写、内部收发回环和Flash数据核对 |
| q / Q | 输出Console exited.并退出；仿真终端正常结束 |

页号支持大小写；非法页号会重新提示，ESC取消。命令和页号等待期间忽略
空格、Tab、CR和LF；其他未知命令明确报错。回显模式保留原始字节。
回显中的q/Q仍作为普通字符，先按ESC返回主提示符再退出。
实际硬件在退出信息发送完成后停留于等待循环，外部复位可重新启动程序。

每个演示页256字节，位于Flash偏移 `0x10000..0x10fff`，对应CPU地址
`0x30010000..0x30010fff`。页号p、字节偏移i处的数据为 `(i+53*p) mod 256`。
ASCII列仅显示0x20..0x7e，其余显示点号。页查看读取实际Flash内容。

自检逐次写读SCR的00/55/AA/FF，发送A5进行UART内部回环并检查返回值，
随后核对16页各16个分布测试点，共256字节，包含各页首尾和非对齐字节。
失败时输出UART FAIL或FLASH FAIL并返回提示符。Flash检查不是全镜像CRC；
UART回环只覆盖内部收发路径，外部RX/TX连线由交互和仿真回归检查。

## 输入节奏

输出按LSR状态轮询发送，可持续输出超过FIFO容量的数据。UART没有硬件流控；
输入使用16字节RX FIFO，查看整页或自检期间应等待下一个提示符再发送命令。
回显适合交互及小块发送，不保证任意波特率下的无限连续流。
检测到接收溢出、奇偶、帧或break错误时清空输入并报告UART RX error。

## 固件与验证

[console.S](console.S)是手写的受限汇编；[console_tables.py](console_tables.py)
生成Flash常量、字节查表和跳转表。条件判断使用ADD/LBU/LW/JALR组合，
无需修改CPU。x2仅作为一个返回地址寄存器，未用于内存栈。
链接脚本拒绝可写data/bss和代码与测试页重叠。
[check_console.py](check_console.py)逐条解码ELF执行段，拒绝不支持的指令和x16以上寄存器。

仿真仅通过SPI和UART引脚与SoC交互。独立Python期望模型核对完整串口字节流；
包括h/i/e/d/t/q、回显字节集合、16页全部数据、非法输入、重复自检、损坏Flash数据、
错误停止位恢复、复位恢复、q/Q退出后停止响应及复位重启，以及输出不匹配和超时的负向用例。
RTL检查全部16页；门级检查0/1/F页及损坏后的3页，其他命令检查共用同一脚本。
结果及源文件哈希保存在 `build/console_tests/`；门级使用功能模型，无SDF。

当前验收：

| 配置 | 用例结果 |
|---|---|
| RTL：SYS50MHz / SPI25MHz / UART DIV=27 | 9项通过，含2项预期拒绝 |
| RTL：SYS100MHz / SPI50MHz / UART DIV=54 | 9项通过，含2项预期拒绝 |
| CX55功能网表：SYS50MHz / SPI25MHz / UART DIV=27 | 8项通过，含2项预期拒绝 |

门级与同频RTL的共有用例在输出字节数、输入字节数、SPI读取次数和周期上完全一致。
交互终端q/Q退出、回显隔离和终端设置恢复已检查。固件执行段440条指令，镜像69632字节，
其中包含到0x10000测试区之间的填充。已完成结果的索引为 `build/console_tests/validation.json`。

仿真脚本支持 `expect HEX`、`send HEX`、`badstop HEX`、`wait CYCLES`、`reset`，
通过 `--script FILE` 加载；`--trace FILE`可记录VCD。脚本逐字节匹配输出，
非预期输出、错误停止位、Flash时序错误或SoC fault均导致失败。
