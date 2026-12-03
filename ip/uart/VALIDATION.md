# UART 验证与实现参数

> 验证结果须绑定对应输入摘要；路径配置整理后的复测范围见
> [验证说明](../../docs/VERIFICATION.md)。


集成规则见 [README.md](README.md)。`build/manifest.json` 绑定RTL、约束、库、
测试模型及结果；`make acceptance` 执行完整流程。本文记录当前版本的确定行为。

## 功能范围

APB零等待，寄存器按字节偏移0..7寻址；PWDATA按地址低两位选lane，读字节复制
到四个lane。支持ENDIAN_BIG。地址高位、PSTRB和PPROT不参与内部译码，PSLVERR恒0。

收发各16字节FIFO，5..8数据位，无/奇/偶/mark/space校验，1/1.5/2停止位，
16倍接收采样，16位分频，break、回环、RX触发/超时/线路错误、THRE及modem中断。
MCR读0；FCR bit0不能关闭FIFO；无自动RTS/CTS、DMA、9bit或多数采样投票。

THR接受时锁存数据；FIFO满且无有效出队时拒收新数据；空FIFO同时读写保留新数据；
RX出队清对应错误标志，同地址入队优先；TX满时有效同时出入队不报告溢出。
软件仍须按容量和LSR状态发送，APB完成不等待串行帧结束。

## 验证覆盖

- 独立串口编码/解码器检查40种字长、校验和停止位组合；256种字节双向并行，
  随机数据及±2%速率差，逐位内容、起始位和停止位时长。
- APB字节lane、SCR全256值、DLAB/DLL/DLM、大小端、地址别名、PSTRB语义及背靠背写。
- FIFO队列模型5039次操作，1245次同时出入队，含满替换、空同时读写、回绕、溢出和清空。
- RX触发1/4/8/14、超时、奇偶/帧/break错误、读清、false-start、回环、modem状态、
  中断优先级和IER屏蔽。
- 每组142次复位，包含TX与RX途中各20次亚周期短复位；DIV=0禁用和重启，
  13个分频边界，最大DIV=65535。
- RTL运行100/约300MHz和big-endian配置，CX55功能网表运行约300/375MHz；无SDF。
- TX、RX及位时间故障注入必须触发检测器；Verilator lint通过。

| 用例 | 结果 |
|---|---|
| rtl_5000_0 | UART_PASS apb=3817 tx=410 rx=563 formats=40 error_cases=4 resets=142 gate=0 |
| rtl_1667_0 | UART_PASS apb=3817 tx=410 rx=563 formats=40 error_cases=4 resets=142 gate=0 |
| rtl_5000_0_be | UART_PASS apb=3817 tx=410 rx=563 formats=40 error_cases=4 resets=142 gate=0 |
| gate_1667_0 | UART_PASS apb=3817 tx=410 rx=563 formats=40 error_cases=4 resets=142 gate=1 |
| gate_1334_0 | UART_PASS apb=3817 tx=410 rx=563 formats=40 error_cases=4 resets=142 gate=1 |
| rtl_5000_1 | EXPECTED_FAILURE |
| rtl_5000_2 | EXPECTED_FAILURE |
| rtl_5000_3 | EXPECTED_FAILURE |

EXPECTED_FAILURE表示检查器检出预期故障。顺序等价参考包含上述明确的FIFO/THR语义，
对应证明1010点通过；通用综合结果到最终CX55网表的映射等价为
859点通过，均无未证明点。范围限于记录的参考、综合前端和单元功能模型，
不等同于完整16550认证或模拟电气行为证明。

## CX55核心参数

评估顶层 `uart_ip`，EXTERNAL_MODEM=1，IRQ及modem接口均保留。
CX55 TT映射、七角STA，输出负载50fF，最大IO预算0.5ns，setup/hold不确定度
0.15/0.05ns。仅异步RX入口和reset设false-path，同步器级间正常检查，无multicycle。

| 指标 | 当前结果 |
|---|---:|
| Liberty cell area | 7890.40 |
| 单元数 | 3011 |
| 七角通过点 | 378.79 MHz |
| 相邻失败点 | 380.23 MHz |
| 最差hold | +0.0249 ns |

| PCLK MHz | 七角最差setup ns |
|---|---:|
| 100.00 | +7.3621 |
| 200.00 | +2.3621 |
| 250.00 | +1.3621 |
| 300.00 | +0.6955 |
| 333.33 | +0.3621 |
| 400.00 | -0.1379 |

面积为库单元面积之和；频率边界只适用于此预布局网表和约束。
可用300MHz作为独立IP后端评估目标，该点setup约0.70ns。约25ps的hold余量
须在CTS/布线后复核。核心关键路径为APB地址到读数据，SoC频率应由整机约束决定。

`baud=PCLK/(16*DIV)`，连续8N1发送每字节160*DIV个PCLK。
100MHz、DIV=54约115741 baud；300MHz、DIV=1为18.75Mbaud。
外部对端、PAD、电平转换和板线须支持所选速率；提高PCLK不改变对端协议要求。

评估无CTS、布线寄生、SDF或同步器MTBF签核。外部modem须先同步，复位应同步释放。
原始数据位于 `build/optimized/`、`build/timing_limit/` 和各用例JSON/日志。
