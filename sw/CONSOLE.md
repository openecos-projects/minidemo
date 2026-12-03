# ECOS mini console

控制台在原版UART和SPI Flash组成的SoC上执行。默认系统50MHz、SPI25MHz，
UART为8N1、DIV=27，约115741 baud。程序从Flash取指，无RAM、无栈。

在old_release根目录运行 `make run`，输入单字符命令，无需回车：

| 命令 | 行为 |
|---|---|
| h / H | 显示帮助 |
| i / I | 显示CPU、原版IP配置和数据窗口 |
| e / E | 回显字节，ESC返回 |
| d / D | 输入0–F页号，查看256字节的十六进制和ASCII |
| t / T | UART SCR读写、内部回环和Flash数据核对 |
| q / Q | 等待退出信息发送完成后停止程序，交互仿真正常退出 |

实际硬件在退出后停留于等待循环，复位可重新启动。回显中的q/Q是普通数据，
须先按ESC返回主提示符。Ctrl-]或Ctrl-C可强制退出仿真。
非法命令和页号会报告错误；命令等待期间忽略空格、Tab、CR和LF。

演示数据在Flash偏移 `0x10000..0x10fff`，对应CPU地址 `0x30010000..0x30010fff`。
页p中字节i的值为 `(i+53*p) mod 256`。页查看读取实际Flash内容。
自检核对SCR的00/55/AA/FF、A5内部回环，以及16页各16个分布数据点，共256字节。
检测到错误时报告UART FAIL或FLASH FAIL。接收错误会清空输入并提示UART RX error。

UART没有硬件流控，RX FIFO为16字节；查看页或运行自检时请等待下一个提示符再输入。
回显适合交互和小块发送，不保证无限连续流。

`make console-demo` 自动演示并退出；`make console-test` 运行完整引脚回归：
全部命令、回显字节集合、16页数据、非法输入、重复自检、损坏Flash数据、
错误停止位、复位恢复、q/Q退出后停止响应与重启，以及输出不匹配和超时拒绝。
每次回归保存输入文件哈希和完整日志。

镜像是 `build/console.bin`，仿真器是 `build/console_obj/Vminidemo`。
`console.S` 使用CPU支持的指令；`console_tables.py` 生成Flash中的常量和跳转表；
`check_console.py` 解码执行段，拒绝不支持的指令或x16以上寄存器。
链接脚本拒绝可写data/bss和代码与测试页重叠。

仿真器接受 `--script FILE` 和 `--trace FILE`；脚本支持 `expect HEX`、`send HEX`、
`badstop HEX`、`wait CYCLES`、`reset`。输出逐字节核对，额外输出、串口停止位错误、
Flash协议或时序错误、SoC fault均导致失败。
