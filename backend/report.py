#!/usr/bin/env python3
"""Audit the two delivered SDCs, netlist connectivity and actual STA evidence."""
import hashlib
import json
from pathlib import Path
import re
from run import OUT, ROOT, HERE

digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
net=OUT/'repaired/minidemo.v';nh=digest(net)
proof=json.loads((OUT/'repaired/repair_check.json').read_text())
assert proof['repaired_netlist_sha256']==nh
manifest=json.loads((OUT/'synth/manifest.json').read_text())
for f,h in manifest['sources'].items():assert digest(ROOT/f)==h,f
design=json.loads((OUT/'repaired/repaired.json').read_text())['modules']['minidemo']
cells=design['cells'];ports=design['ports'];sinks={}
for name,c in cells.items():
    for pin,bits in c['connections'].items():
        if c['port_directions'][pin]=='input':
            for bit in bits:sinks.setdefault(bit,[]).append((name,pin))
def endpoints(port):
    todo=list(ports[port]['bits']);seen=set();found=set()
    while todo:
        bit=todo.pop()
        if bit in seen:continue
        seen.add(bit)
        for name,pin in sinks.get(bit,[]):
            c=cells[name]
            if c['type'].startswith('DFF'):found.add(name+'/'+pin)
            else:
                todo.extend(b for p,bs in c['connections'].items()
                            if c['port_directions'][p]=='output' for b in bs)
    return found
assert endpoints('uart_rx')=={'u_uart_rx_meta/D'}
assert endpoints('spi_miso')=={'u_spi_miso_sample/D'}
ties={name+'/D' for name,c in cells.items() if c['type'].startswith('DFF')
      and c['connections'].get('D',[None])[0] in ('0','1')}
allowed={'spi_sck','u_uart_rx_meta/D'}|ties
lines=['# minidemo 全 SoC 约束评估','',
       '交付目录 constraints/ 只包含 synthesis.sdc 和 sta.sdc。每个文件独立可用；按 ECOS_SoC2609 的主时钟、派生时钟、IO、例外分段组织。',
       '默认集成为优化UART（uart_opt_uart_apb）和spi_fast。SYS=100 MHz（10 ns），SPI=50 MHz；spi_fast使用安全停钟和恢复等待。','',
       '| 约束 | CX55 工艺角 | 最差 setup ns | 最差 hold ns | 电气违例 |',
       '|---|---|---:|---:|---:|']
allrows=[]
for mode in ['synthesis','sta']:
    folder=OUT/('final_'+mode)
    rows=json.loads((folder/'summary.json').read_text())
    assert len(rows)==7
    for r in rows:
        assert r['netlist_sha256']==nh
        assert r['constraint_sha256']==digest(HERE/'constraints'/(mode+'.sdc'))
        assert r['period_ns']==10
        for k in ['SETUP','HOLD','REG_SETUP','REG_HOLD','MISO_SETUP','MISO_HOLD',
                  'SPI_SETUP','SPI_HOLD','RESET_SETUP','RESET_HOLD','SYNC']:
            assert r['checks'][k]['worst_slack_ns'] is not None,(mode,r['corner'],k)
            assert r['checks'][k]['worst_slack_ns']>=0,(mode,r['corner'],k)
        assert r['rule_violations']==0
        log=(folder/(r['corner']+'_p10')/'sta.log').read_text()
        assert 'Error:' not in log
        check=log.split('### CHECK_SETUP\n')[1].split('### ')[0]
        listed={s.strip() for s in check.splitlines() if s.startswith('  ')}
        assert listed<=allowed,(r['corner'],listed-allowed)
        assert not re.search(r'unclocked|multiple clock|missing set_input_delay|combinational loop',check)
        assert all('output port missing set_output_delay' in w or 'unconstrained endpoints' in w
                   for w in r['warnings']),r['warnings']
        setup=r['checks']['SETUP']['worst_slack_ns'];hold=r['checks']['HOLD']['worst_slack_ns']
        lines.append(f'| {mode} | {r["corner"]} | {setup:.4f} | {hold:.4f} | 0 |')
        allrows.append(r)
lines += ['', '评价范围与结论：','',
    f'- 按端点设置数据延迟，hold目标 50 ps；14 个视图最差 hold 为 {min(r["checks"]["HOLD"]["worst_slack_ns"] for r in allrows):.4f} ns，已扣除 0.10 ns hold uncertainty。降低频率不能改善同沿 hold；预布局余量不能替代 CTS/RC/OCV 签核。',
    '- CPU 寄存器的保持反馈仍正常检查；UART 级间和 SPI复位保持链均参与 hold 修复。各角实际最差路径以对应 sta.log 为准。',
    '- Yosys/ABC 不直接解释 SDC。本流程使用相同的 10 ns 周期、输入驱动和 15 fF ABC 负载映射，再由 OpenSTA 实际加载两份完整 SDC，检查最终 50 fF 外部负载及所有 IO/例外。',
    '- 已审核 Yosys 的寄存器堆初始解析越界提示：原模块默认 ADDR_WIDTH=1，但实际实例重新参数化为 ADDR_WIDTH=5、DATA_WIDTH=32；最终使用该参数化实例。最终 hierarchy/check 无黑盒或连接错误，未推导 latch。',
    f'- 对原始综合网表加入实际 CX55 输出/hold 缓冲，门换型数 {proof["upsized_cells_proven"]}。约束没有因此放宽。实现缓冲的恒等函数经 Yosys SAT 证明；逐一核对全部原 cell 的连接、类型与时序单元。',
    f'- 变换检查覆盖 {proof["original_cells_checked"]} 个映射cell、{proof["identity_buffers_proven"]} 个实现缓冲。这个检查针对网表修复，不宣称完成 RTL 到门级的全设计形式等价。',
    '- check_setup 的已审计提示仅包括：spi_sck 是时钟输出，不需要数据 output_delay；UART RX 第一级 D 是明确的异步例外；UART modem 固定电平寄存器的 D 为常量。无其他遗漏时钟或动态端点。',
    '- 已从网表追踪验证：uart_rx 只到同步器第一级 D；spi_miso 只到 miso_sample/D。UART 级间和 CPU/APB 路径保持单周期检查。',
    '- reset 不设置 false_path 或 case_analysis；要求外部复位控制器提供相对 SYS 上升沿 0.10–0.50 ns 的干净信号。CPU 同步复位及外设 recovery/removal 均参与检查。异步板级复位须先同步，约束不能代替该电路。',
    '- 理想布线、无 pad/SPEF/CTS/SI/OCV；STA 传播已有标准单元时钟延迟，并计入 setup/hold uncertainty=0.20/0.10 ns。结果是预布局合理性/收敛验证，不能当成布局布线签核。',
    '', '复现：从 minidemo 根目录运行 python3 backend/evaluate.py。',
    '证据位于 out/final_sta、out/final_synthesis、out/repaired/repair_check.json。',
    '两份约束独立 source 即可；STA 文件在有 SPEF 时应在读入寄生之后加载。','']
(HERE/'REPORT.md').write_text('\n'.join(lines))
print('All 14 constraint/corner cases and endpoint audits passed:',HERE/'REPORT.md')
