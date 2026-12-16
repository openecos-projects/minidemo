# APB UART IP

可综合UART，顶层为 `uart_ip`，RTL保留原作者版权声明。模块采用 `uart_opt_`
前缀，可与工程中的其他UART实例共存。接口、寄存器和集成规则如下，验证结果见
[VALIDATION.md](VALIDATION.md)。

接收器在准备状态的采样计数器采用一次无条件递减，零值回卷到 15。
该状态每个寄存器每拍只有一次有效赋值，RTL 和映射网表必须保持相同接收周期。
`sim/cycle_mapping.py --std-lib <liberty>` 以直接 RTL 仿真为参考，逐周期核对实际
映射接收器的 FIFO push、计数、数据和状态；覆盖 64 种格式、break 和随机操作。
加 `--negative --out build/uart_cycle_mapping_negative` 检查含重叠非阻塞赋值的
错误映射是否被拒绝，避免只用同一综合前端产生的两个模型互相证明。

## 集成

复制 `rtl/`，以SystemVerilog方式编译 `files.f` 中的文件，include路径指向
`rtl/`。RTL没有PDK单元实例；
`uart_opt_uart_apb` 提供APB和RX/TX封装；`uart_ip` 提供IRQ和modem信号。

`uart_ip` 使用APB与串口端口，并提供以下参数和控制接口：

| 端口/参数 | 用法 |
|---|---|
| EXTERNAL_MODEM=0（默认） | 使用固定modem输入4'b1000 |
| EXTERNAL_MODEM=1 | 使用modem_inputs[3:0]，顺序CTS/DSR/RI/DCD，使用内核电平约定 |
| irq | 高有效中断，IIR识别来源 |
| rts/dtr | MCR原始控制位；如需低有效RTSn/DTRn，在外部取反 |
| modem_inputs | modem输入没有内部同步器；外部输入先同步到clk再接入 |
| uart_rx | 内部有两级同步器，保留async_reg属性 |
| resetn | 低有效异步复位；集成方应同步释放，且保持clk运行 |

## 寄存器

寄存器是**字节偏移0..7**，不是4字节间隔。写入字节由地址低2位选择
PWDATA中的lane；默认little-endian，定义ENDIAN_BIG可切换lane顺序。
读出的一个字节复制到PRDATA四个lane。PREADY=PSEL&&PENABLE，PSLVERR恒0；
PSTRB/PPROT和地址高位被忽略。上层总线负责设备地址译码。

| 偏移 | 读 | 写 |
|---|---|---|
| 0 | RBR；DLAB=1时DLL | THR；DLAB=1时DLL |
| 1 | IER；DLAB=1时DLM | 同左 |
| 2 | IIR | FCR：bit1清RX FIFO，bit2清TX FIFO，[7:6]触发档位 |
| 3 | LCR | LCR：数据位、停止位、校验、break、DLAB |
| 4 | 读0 | MCR：DTR/RTS/OUT1/OUT2/loopback |
| 5 | LSR，DLAB=0时读取触发错误状态清除 | 忽略 |
| 6 | MSR，DLAB=0时读取触发变化状态清除 | 忽略 |
| 7 | SCR | SCR |

LSR[4:2] 与队首数据同时可读，依次表示 break、帧错误和奇偶校验错误。
读取 LSR 清除已观察的错误，下一字节即使错误相同也会重新报告。
先读 RBR 仍保留未读错误。RX FIFO 复位清除接收错误，溢出与 LSR 读取同拍时保留新溢出。

支持16字节TX/RX FIFO、5/6/7/8数据位、无/奇/偶/mark/space校验、
1停止位或5-bit下1.5停止位/其余2停止位、发送break、接收break/校验/帧错误、
RX触发1/4/8/14、接收超时、THRE、modem中断和回环。FCR bit0不关闭FIFO；
没有自动RTS/CTS流控、DMA、9-bit或多数采样投票。

**FIFO行为**：TX在THR写入被接受时锁存数据；满FIFO且无有效出队时丢弃新入队而不
覆盖队首；空FIFO同时push/pop保留新字节；RX同时push/pop清除出队错误标志；
满TX FIFO同时有效出入队不报溢出。

非回环时MSR[7:4]按DCD/RI/DSR/CTS顺序反映传入电平；回环时分别取
MCR的OUT2/OUT1/DTR/RTS。MSR[3:0]记录外部modem输入的任意变化，RI包括双沿，
变化检测不使用回环输出；读清周期优先于新变化。THRE置位受LCR对应的阻塞计数
控制，不能将THRE视为发送线路已空闲；改变配置前应等待TEMT。

## 波特率与使用

`baud = PCLK / (16 * DIV)`，DIV为DLL/DLM组成的16位数，1..65535；0关闭
波特率使能。设置DLAB后先写DLM、再写DLL触发重装，最后清DLAB。
改变帧格式或分频前先等待LSR.TEMT，软件按LSR/FIFO容量避免溢出。

8N1连续发送每字节需要160*DIV个PCLK。DIV=1且FIFO持续有数据时，
每字节消耗start+8data+stop共10个位时间。

100MHz集成例：DIV=54约115741 baud，误差约+0.47%；DIV=625是精确10000 baud。
独立IP可评估PCLK300MHz、DIV=1的18.75Mbaud。后者要求对端、PAD、电平转换器
及板线均支持；SoC应使用其整机约束确定时钟。

## 验证和复现

```sh
make test         # lint、独立串口模型、FIFO模型、分频边界
make acceptance   # 再加CX55综合、七角STA/边界、门级、负向用例和等价
```

默认工具沿用当前minidemo环境中的Yosys、Verilator、Icarus和OpenSTA；
CX55路径在sim/synth.py中，门级功能模型复用
`../../build/vendor_flash/cx55_functional.v`。这些不是RTL集成依赖。
`constraints/core.sdc` 包含完整时钟、APB预算及50fF输出负载；只有复位和
异步RX入口设false-path，RX同步级之间正常检查。没有multicycle例外。

核心评估使用理想时钟，无布局布线寄生、SDF回标或亚稳态MTBF签核。
modem接口的同步、复位撤销、CTS后hold修复和实际串口电气时序仍由集成流程处理。
lint只豁免模块文件名、未使用信号/参数和casex；其它警告按错误处理。
