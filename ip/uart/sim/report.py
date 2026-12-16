#!/usr/bin/env python3
"""Render current UART specifications from recorded validation artifacts."""
import json,pathlib,re
P=pathlib.Path(__file__).resolve().parents[1];B=P/'build'
read=lambda name:json.loads((B/name).read_text())
stats=read('optimized/stats.json')['modules']['\\uart_ip'];timing=read('optimized/timing.json')
limit=read('timing_limit/results.json')['limits']['optimized']
eq=read('equivalence/result.json');mapped=read('mapped_equivalence/result.json')
names=['rtl_5000_0','rtl_1667_0','rtl_5000_0_be','gate_1667_0','gate_1334_0','rtl_5000_1','rtl_5000_2','rtl_5000_3']
table=[]
for name in names:
 row=read(name+'.json');m=re.search(r'UART_PASS .*',row['log'])
 table.append(f"| {name} | {m[0] if m else row['result']} |")
sta='\n'.join(f"| {1000/p:.2f} | {min(r['setup_ns'] for r in timing if r['period_ns']==p):+.4f} |" for p in sorted({r['period_ns'] for r in timing},reverse=True))
text=f'''# UART 验证与实现参数

> 验证结论须匹配源、模型、工具和产物摘要，范围见 [验证说明](../../docs/VERIFICATION.md)。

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
- LSR 轮询覆盖首个可读周期和连续相同帧错误，FIFO 计分板检查读清同拍溢出。
- RX触发1/4/8/14、超时、奇偶/帧/break错误、读清、false-start、回环、modem状态、
  中断优先级和IER屏蔽。
- 每组142次复位，包含TX与RX途中各20次亚周期短复位；DIV=0禁用和重启，
  13个分频边界，最大DIV=65535。
- RTL运行100/约300MHz和big-endian配置，CX55功能网表运行约300/375MHz；无SDF。
- TX、RX及位时间故障注入必须触发检测器；Verilator lint通过。

| 用例 | 结果 |
|---|---|
{chr(10).join(table)}

EXPECTED_FAILURE表示检查器检出预期故障。顺序等价参考包含上述明确的FIFO/THR 和 LSR 读清语义，
对应证明{eq['points']}点通过；通用综合结果到最终CX55网表的映射等价为
{mapped['points']}点通过，均无未证明点。范围限于记录的参考、综合前端和单元功能模型，
不等同于完整16550认证或模拟电气行为证明。

## CX55核心参数

评估顶层 `uart_ip`，EXTERNAL_MODEM=1，IRQ及modem接口均保留。
CX55 TT映射、七角STA，输出负载50fF，最大IO预算0.5ns，setup/hold不确定度
0.15/0.05ns。仅异步RX入口和reset设false-path，同步器级间正常检查，无multicycle。

| 指标 | 当前结果 |
|---|---:|
| Liberty cell area | {stats['area']:.2f} |
| 单元数 | {stats['num_cells']} |
| 七角通过点 | {1000/limit['pass_period_ns']:.2f} MHz |
| 相邻失败点 | {1000/limit['fail_period_ns']:.2f} MHz |
| 最差hold | {min(r['hold_ns'] for r in timing):+.4f} ns |

| PCLK MHz | 七角最差setup ns |
|---|---:|
{sta}

面积为库单元面积之和；频率边界只适用于此预布局网表和约束。
setup 和 hold 余量须在 CTS 和布线后复核，SoC 频率应由整机约束决定。

`baud=PCLK/(16*DIV)`，连续8N1发送每字节160*DIV个PCLK。
100MHz、DIV=54约115741 baud；300MHz、DIV=1为18.75Mbaud。
外部对端、PAD、电平转换和板线须支持所选速率；提高PCLK不改变对端协议要求。

评估无CTS、布线寄生、SDF或同步器MTBF签核。外部modem须先同步，复位应同步释放。
原始数据位于 `build/optimized/`、`build/timing_limit/` 和各用例JSON/日志。
'''
(P/'VALIDATION.md').write_text(text)
print('REPORT_PASS',P/'VALIDATION.md')
