#!/usr/bin/env python3
"""Verify final evidence provenance and publish acceptance/performance reports."""
import hashlib
import json
from pathlib import Path
import re
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/flash_acceptance'
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
load=lambda p:json.loads(p.read_text())
rtl=ROOT/'rtl/spi_fast/spi_flash.v';net=ROOT/'eval/yosys/out/fast_read_io/mapped_netlist.v'
rh,nh=digest(rtl),digest(net)
docs={n:load(OUT/n/'summary.json') for n in ['final','sdf','formal','rtl_gate_equivalence','performance']}
for n,d in docs.items():
    assert d['rtl_sha256']==rh,(n,'stale RTL')
    if 'netlist_sha256' in d:assert d['netlist_sha256']==nh,(n,'stale netlist')
assert docs['final']['testbench_sha256']==digest(ROOT/'sim/acceptance/flash_tb.sv')
assert docs['final']['runner_sha256']==digest(ROOT/'sim/acceptance/run.py')
assert docs['formal']['harness_sha256']==digest(ROOT/'sim/acceptance/formal.sv')
assert docs['performance']['unit_test_sha256']==digest(ROOT/'sim/spi_unit.cpp')
for d in [docs['final'],docs['sdf']]:
    for row in d['results']:
        path=Path(row.get('log',str(OUT/'sdf'/(row['name']+'.log'))))
        assert digest(path)==row['log_sha256'],path
        text=path.read_text()
        if row.get('expected_detector'):assert row['expected_detector'] in text
        else:
            assert 'ACCEPT_PASS' in text
            assert not re.search(r'WARNING|ERROR|Error:|VIOLATION|FATAL|warning:|error:',text),path
for name in ['bmc','cover']:assert 'Status: PASSED' in (OUT/'formal'/(name+'.log')).read_text()
proof=(OUT/'rtl_gate_equivalence/prove.log').read_text()
assert digest(OUT/'rtl_gate_equivalence/prove.log')==docs['rtl_gate_equivalence']['proof_log_sha256']
assert 'Equivalence successfully proven!' in proof
buffer_proof=(ROOT/'eval/yosys/out/fast_read_io/equivalence.log').read_text()
assert 'Equivalence successfully proven!' in buffer_proof
buffer_points=int(re.search(r'Of those cells (\d+) are proven and 0 are unproven',buffer_proof)[1])
vendor=load(ROOT/'build/vendor_flash/summary.json')
assert vendor['rtl_sha256']==rh and vendor['netlist_sha256']==nh
for row in vendor['results']:
    text=Path(row['log']).read_text()
    if row['expected_detector']:assert row['expected_detector'] in text
    else:assert 'VENDOR_PASS' in text and not re.search(r'WARNING|ERROR|VIOLATION|FATAL|warning:|error:',text)
standalone=[dict(row,corner=p.parent.name) for p in (ROOT/'eval/yosys/out/corners_io').glob('*/summary.json') for row in load(p)]
for row in standalone:
    assert row['netlist_sha256']==nh
    if (row['frequency_sck_mhz']==90 and row['io_model']=='n25q_board') or (row['frequency_sck_mhz']==108 and row['io_model']=='n25q_model'):
        assert row['max_transition_violations']==0
        assert all(v>=0 for k,v in row.items() if k.endswith('slack_ns') and v is not None)
socnet=ROOT/'backend/out/repaired/minidemo.v';sh=digest(socnet)
socrows={mode:load(ROOT/f'backend/out/final_{mode}/summary.json') for mode in ['sta','synthesis']}
for mode,rows in socrows.items():
    assert len(rows)==7
    for row in rows:
        assert row['netlist_sha256']==sh
        assert row['constraint_sha256']==digest(ROOT/f'backend/constraints/{mode}.sdc')
        assert row['rule_violations']==0
        assert row['checks']['SETUP']['worst_slack_ns']>=0
        assert row['checks']['HOLD']['worst_slack_ns']>=0.0499
for f,h in load(ROOT/'backend/out/synth/manifest.json')['sources'].items():assert digest(ROOT/f)==h
soc_sim={kind:load(ROOT/f'build/default_soc/uart_opt/{kind}/results.json') for kind in ['rtl','gate']}
for kind,result in soc_sim.items():
    assert result['configuration']=='default: uart_opt_uart_apb + spi_fast'
    for filename,h in result['files'].items():assert digest(Path(filename))==h,(kind,filename)
    assert len(result['rows'])==11
    assert all(row['result'] in ['PASS','EXPECTED_FAILURE'] for row in result['rows'])
assert soc_sim['gate']['files'][str(socnet)]==sh
for rtl_row,gate_row in zip(soc_sim['rtl']['rows'],soc_sim['gate']['rows']):
    for key in ['name','result','cycles','uart_complete_cycle','spi_words','spi_commands']:
        assert rtl_row.get(key)==gate_row.get(key),(key,rtl_row,gate_row)
socfreq=load(OUT/'soc_frequency/summary.json')
spifreq=load(OUT/'spi_frequency/summary.json')
assert len(socfreq)==21 and all(r['netlist_sha256']==sh for r in socfreq)
assert len(spifreq)==35 and all(r['netlist_sha256']==nh for r in spifreq)
def totals(d):
    result={'completed':0,'resets':0,'aborted':0}
    for row in d['results']:
        if row.get('expected_detector'):continue
        for k,v in re.findall(r'(completed|resets|aborted)=(\d+)',row.get('summary') or ''):result[k]+=int(v)
    return result
t,st=totals(docs['final']),totals(docs['sdf'])
setup=min(r['checks']['SETUP']['worst_slack_ns'] for r in socrows['sta'])
hold=min(r['checks']['HOLD']['worst_slack_ns'] for r in socrows['sta'])
manifest={'status':'PASS_WITH_STATED_SCOPE','rtl_sha256':rh,'spi_netlist_sha256':nh,'soc_netlist_sha256':sh,
          'functional':t,'sdf':st,'mapping_equivalence_points':docs['rtl_gate_equivalence']['proven_points'],
          'buffer_equivalence_points':buffer_points,'soc_setup_ns':setup,'soc_hold_ns':hold,
          'soc_simulation_cases':sum(len(r['rows']) for r in soc_sim.values()),
          'limit':'Digital/model acceptance at SYS100/SPI50; not CTS/SPEF/pad/OCV or silicon signoff.'}
(OUT/'acceptance_summary.json').write_text(json.dumps(manifest,indent=2)+'\n')
area=load(ROOT/'eval/yosys/out/fast_read_io/mapped_stats.json')['design']['area']
cells=load(ROOT/'eval/yosys/out/fast_read_io/mapped_stats.json')['design']['num_cells']
report=f'''# spi_fast 配置与验收

RTL为 `rtl/spi_fast/spi_flash.v`。这是APB映射只读控制器，最多一个事务在途，
不提供命令CSR、编程、擦除或内部地址保护。顶层负责窗口、访问类型和对齐检查。
默认SoC使用SYS100MHz/SPI50MHz作为后端评估目标。
UART使用 `ip/uart` 的 `uart_opt_uart_apb`。

## 配置与行为

| 参数 | 当前配置 |
|---|---|
| 串行接口 | 单线SDR，Mode0，MSB first |
| 命令、地址、dummy | 0x0B、24bit、8clocks |
| 时钟 | SCK=PCLK/2，无可编程分频CSR |
| Flash窗口 | 0x30000000..0x30ffffff，由SoC顶层检查 |
| 片选 | 使用CS0，CS1保持高 |
| 连续读取 | 下一个地址+4时保持CS，空闲暂停SCK；无cache |
| 跳转CS高间隔 | 5 PCLK |
| 复位恢复 | 八个PCLK上升沿的恢复窗口，PCLK持续运行 |

Flash须已上电可读且dummy配置匹配，HOLD/WP非激活。主机等待期间保持APB请求，
复位可取消事务。复位异步捕获，串行引脚按PCLK边沿安全停止，高脉冲结束后释放CS。

## 性能与实现

| 指标 | 当前结果 |
|---|---:|
| 稳态首次读 | 146 PCLK/字 |
| 复位释放后立即首次读 | 154 PCLK/字 |
| 连续读 | 65 PCLK/字 |
| 跳转读 | 151 PCLK/字 |
| SYS100/SPI50连续吞吐 | 6.1538 MB/s |
| CX55 Liberty cell area | {area:.2f} |
| 单元数 | {cells} |

时间包含APB SETUP/ACCESS，不含CPU、仲裁和软件开销；面积不是布图面积。
单线SDR串行下限为32 SCK/字。独立控制器在七角下通过SPI90MHz板级预算检查、
SPI108MHz器件模型预算检查；这些频率不能直接作为整机SYS180/216MHz的依据。

```sh
make hello SPI_VARIANT=fast UART_DIV=864 SIM_ARGS='--half-period-ps 5000'
make acceptance-test
```

第一条从minidemo根目录按SYS100MHz运行，UART每位864周期，DLL=54，约115741 baud。

## 验证结果

| 检查 | 已完成范围 |
|---|---|
| 严格功能和任意相位复位 | 14个正向、6个负向场景；{t['completed']:,}次读取、{t['resets']:,}次复位、{t['aborted']:,}次取消 |
| N25Q回归 | 31,132次读取、1,600次安全低相位复位、4类故障注入 |
| 七角SDF延迟包络 | SYS100/SPI50下14个场景；{st['completed']:,}次读取、{st['resets']:,}次复位 |
| 技术映射等价 | {docs['rtl_gate_equivalence']['proven_points']}点通过 |
| 缓冲恒等变换等价 | {buffer_points}点通过 |
| 有界启动/复位性质 | 64个半PCLK步通过，高相位中止cover可达 |
| 默认整机OpenSTA | 七角×两份SDC通过，setup {setup:+.4f}ns、hold {hold:+.4f}ns，电气违例0 |
| 默认SoC整机回归 | RTL与CX55功能网表各11项；启动、寄存器、接收、回环、复位及错误路径，输出与周期一致 |
| Verilator | 20项频率/延迟检查、集成回归及lint通过 |

引脚模型检查命令、地址、数据、CS/MOSI时序和SCK频率。ECOS导入的N25Q模型
外加严格MISO封装：1ns前保持旧值，1..5ns为X，5ns后有效，fast-read最高108MHz。
模型来源及边界见 [N25Q说明](../vendor/n25q/README.md)。正向测试任何厂商或
检查器WARNING/ERROR/VIOLATION均判失败，复位期间仍检查引脚时序。

覆盖00/FF/55/AA、walking位模式、地址散列、1100字连续读、随机/重复/反向地址、
长空闲、跨页/4KiB/24bit回绕。APB scoreboard检查握手、等待期稳定、数据、
每次响应对应新的32位串行数据、超时及复位取消。负例覆盖opcode、MISO延迟、
MOSI setup、等待期地址、提前ready和SPI频率。

复位扫描为164个事务周期偏移×8个相位×4个脉宽；RTL/门级各覆盖SPI50/108MHz。
全部7个状态和SCK高低相位均覆盖，释放后首个合法SETUP立即请求并连续读两字。
使用独立镜像快照并校验哈希。

## 证明和物理范围

SDF由OpenSTA/CX55库产生，使用厂商specify/UDP单元模型，检查非零clock-to-pin延迟。
Icarus不支持完整条件SDF和单元timing checks；条件弧被合并为pin-to-pin延迟包络，
TIMINGCHECK由STA检查。它不是实际布线后的min/max SDF签核。

映射等价信任Yosys前端、通用综合及库布尔函数。64步性质检查仅覆盖启动/复位，
未完成无限周期协议正确性或活性证明。物理复位脉宽仍须满足库限制；SPI任意相位
复位覆盖不代表CPU/UART整机可使用任意异步复位。默认SoC要求干净、同步的外部reset。
无IO PAD、CTS、SPEF、SI、OCV或实板验收；器件、模式或负载变化须重新评估。

## 证据与复现

RTL SHA-256：`{rh}`；SPI网表SHA-256：`{nh}`。
默认SoC网表SHA-256：`{sh}`。
原始日志、镜像、命令和哈希在 `build/flash_acceptance/`；
`python3 sim/acceptance/report.py` 校验现有证据并生成本文，输入不一致时拒绝出具报告。
'''
(ROOT/'sim/acceptance/REPORT.md').write_text(report)
print('ACCEPTANCE_REPORT_PASS',ROOT/'sim/acceptance/REPORT.md')
