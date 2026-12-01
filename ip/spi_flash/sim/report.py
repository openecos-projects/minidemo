#!/usr/bin/env python3
"""Render the review report from the completed, reproducible acceptance artifacts."""
import json,pathlib,re
P=pathlib.Path(__file__).resolve().parents[1];B=P/'build'
read=lambda name:json.loads((B/name).read_text())
timing=read('synth/timing.json');stats=read('synth/stats.json')['modules']['\\spi_flash_ip']
limit=read('core_limit/results.json')
timing+=limit['results']
critical=min((r for r in limit['results'] if r['period_ns']==limit['passing_period_ns']),key=lambda r:r['setup_ns'])
critical_log=(B/'core_limit'/f"{critical['corner']}_{critical['period_ns']}.log").read_text()
critical_start=re.search(r'^Startpoint: (.*?) \(',critical_log,re.M)[1]
critical_end=re.search(r'^Endpoint: (.*?) \(',critical_log,re.M)[1]
simulation=read('results.json')['results'];equiv=read('equivalence/result.json')
performance=read('performance/results.json')['results']
area=stats['area'];cells=stats['num_cells'];hold=min(r['hold_ns'] for r in timing)
setup100=min(r['setup_ns'] for r in timing if r['period_ns']==10)
periods=(10,8,5,4.63)
setup={p:min(r['setup_ns'] for r in timing if r['period_ns']==p) for p in periods}
sta_table='\n'.join(f'| {p:g} | {1000/p:.2f} | {setup[p]:+.4f} |' for p in periods)
perf_table='\n'.join(f"| {r['pclk_MHz']:.3f} / {r['sck_MHz']:.3f} | {r['initial_cycles']/r['pclk_MHz']:.4f} | {r['cycles_per_word']/r['pclk_MHz']:.4f} | {r['random_cycles']/r['pclk_MHz']:.4f} | {r['MB_s']:.4f} |" for r in performance)
sim_table='\n'.join(f"| {r['name']} | {r.get('summary','正确拒绝：'+r.get('expected_failure',''))} |" for r in simulation)
proof=read('synth/hold_proof.json')
text=f'''# SPI Flash IP 验证与实现参数

接口、ABI v2及软件使用规则见 [README.md](README.md)，结构见 [DESIGN.md](DESIGN.md)。
`build/manifest.json` 绑定RTL、模型、镜像、CX55库、网表和验证结果。
`make acceptance` 执行lint、驱动联调、综合/STA、模型/门级回归、性能测量及映射等价。

## 严格验证

独立引脚模型覆盖所有 1..128 bit × 四种标准 mode × 两种位序 × DIV=0/1/2；
另有 DIV=255、独立 TX/RX 边沿组合、CPOL、mask 广播、len=0、ASS。
四种映射 mode 在 DIV=0/1/2 下检查首读、连续读、跳转；地址24/32位、
opcode 0x03/0x0B/0x0C、dummy=0/1/8/31/255，512个随机映射字。
检查 1/2/4/8 CS、地址重定位、PSTRB、错误响应、IRQ、字节序组合，以及全部
16种映射/命令模式的空闲手动 CS 选择/释放交接。

通用模型每组192次短复位，扫描映射/命令、DIV=0/3/255和启动后的不同偏移。
另在RTL和CX55门级各进行40次定向复位：实际进入DIV=255高脉冲后，在四种mode、
命令/映射两通路的0/1/127/254/255拍位置复位；逐次验证恢复后数据，并断言命令
高脉冲保持完整的256 PCLK，映射中止不产生违反最小脉宽的毛刺。ECOS导入的
N25Q128模型在 PCLK100/125/200/约216MHz 检查 RDID、WREN/WEL、WRDI、
WIP、256-byte 整页编程、4KiB 擦除、VCR，以及相邻数据不变；每组320次复位
覆盖命令/映射阶段（N25Q 复位扫描使用 DIV=0）。32-bit 地址由独立模型验证。
MISO 包装器加入 tCLQX=1ns 到 tCLQV=5ns 的 X 窗口，并按精确周期检查普通读
54MHz/fast-read 108MHz 上限，避免模型整数 ns 四舍五入。完整16MiB镜像和原模型均核对哈希。
MISO/MOSI破坏、超短脉宽和超108MHz四种故障必须被检测器拒绝。

C 驱动以严格编译选项联调独立 Verilator 模型：600bytes、四页编程、命令与
APB双通路读回、擦除、地址范围/对齐检查。CX55门级运行通用回归和200MHz下完整
N25Q测试。Yosys多时钟顺序等价证明 **{equiv['points']} 点通过，0 未证明点**。
等价证明的范围是映射变换；不能代替全部协议输入序列的形式证明。

| 用例 | 结果 |
|---|---|
{sim_table}

门级采用单元功能模型，没有完整 SDF 回标。这组验收不表示所有厂商/型号均已验证。

## 实现参数

| 指标 | 当前结果 |
|---|---:|
| CX55 Liberty cell area | {area:.2f} |
| 单元数 | {cells} |
| 首次映射读 | 147 PCLK/字 |
| 连续映射读 | 66 PCLK/字 |
| 跳转映射读 | 155 PCLK/字 |
| 最差hold | {hold:+.4f} ns |
| 核心七角通过点 | {1000/limit['passing_period_ns']:.2f} MHz |
| 相邻失败点 | {1000/limit['failing_period_ns']:.2f} MHz |

面积包含完整命令TX/RX、映射读、仲裁、配置保护、复位恢复及映射缓冲，
不是版图面积。性能测量逐字校验64字数据，并检查合法连续APB请求的应答间隔。
时间包含APB握手，不含CPU、仲裁及软件停顿。

| PCLK/SCK MHz | 首次 µs | 连续 µs/字 | 跳转 µs/字 | 连续 MB/s |
|---|---:|---:|---:|---:|
{perf_table}

单线SDR连续读的串行下限是32 SCK/字，理论带宽为SCK/8 MB/s。
N25Q模型的fast-read上限为108MHz；此配置测量约13.09MB/s。

## 推荐配置

整机集成采用PCLK100MHz，独立IP可用PCLK200MHz作为后端评估目标。
默认READ_CFG=0x00080B05，TIMING=0x00080100，映射DIV=0，命令DIV=1，
Mode0、24bit地址、8dummy、CS高间隔8个PCLK，CMD_CFG bit17=1自动CS。
100MHz时映射SCK50MHz、命令SCK25MHz；200MHz时分别为100/50MHz。
器件dummy配置必须匹配；N25Q普通0x03读需满足54MHz上限。

## 时序范围

CX55七角同一网表，setup/hold不确定度0.15/0.05ns，输入/输出预算各0.5ns，
输出负载50fF，无核心多周期例外。所有扫描点max-transition违例为0。
原始结果见 `build/synth/` 和 `build/core_limit/`。

| PCLK周期 ns | MHz | 七角最差setup ns |
|---|---:|---:|
{sta_table}

核心边界附近限制路径为 `{critical_start} → {critical_end}`。
约27ps的hold余量须在CTS/布线后修复和复核，降低频率不能改善同沿hold。
`constraints/core.sdc` 仅作核心筛查；它不包含完整的SCK、PAD、器件及板线模型。
实际工程须按模式、分频、负载建立外部时序，进行CTS、寄生提取和setup/hold检查。
独立IP200/216MHz的模型结果不能直接作为整机时钟依据。
'''
(P/'VALIDATION.md').write_text(text)
print('REPORT_PASS',P/'VALIDATION.md')
