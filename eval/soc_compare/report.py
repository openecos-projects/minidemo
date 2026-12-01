#!/usr/bin/env python3
"""Audit source/result hashes, timing exceptions, and publish configuration validation."""
import json,re
from common import *
summaries={};records={};formal={}
load=lambda p:json.loads(pathlib.Path(p).read_text())
def check(files):
 for p,digest in files.items():assert sha(p)==digest,('Stale input/result',p)
for v in VARIANTS:
 b=BUILD/v;inp=load(b/'inputs.json')
 for key in ['sources','flow_sources','constraints','liberties']:check(inp[key])
 assert sha(b/'repaired/minidemo.v')==inp['mapped_netlist']
 repair=load(b/'repaired/repair_check.json');assert repair['repaired_netlist_sha256']==inp['mapped_netlist']
 timing=load(b/'timing.json');assert len(timing)==35
 nominal=[r for r in timing if r['period_ns']==10];assert len(nominal)==14
 assert all(r['checks']['SETUP']['worst_slack_ns']>=0 and r['checks']['HOLD']['worst_slack_ns']>=.0499 and r['rule_violations']==0 for r in nominal)
 for r in timing:
  assert r['netlist_sha256']==inp['mapped_netlist']
  assert r['constraint_sha256']==sha((HERE/'general' if v=='general' else HERE)/'constraints'/(r['mode']+'.sdc'))
 limits=load(b/'timing_limit/results.json');check(limits['files'])
 sims={}
 for kind in ['rtl','gate']:
  s=load(b/kind/'results.json');check(s['files']);assert len(s['rows'])==(14 if v=='general' else 11)
  assert all(r['result'] in ['PASS','EXPECTED_FAILURE'] for r in s['rows']);sims[kind]=s
 for a,z in zip(sims['rtl']['rows'],sims['gate']['rows']):
  assert a['name']==z['name'] and a['result']==z['result']
  for key in ['cycles','uart_complete_cycle','spi_words','spi_commands']:assert a.get(key)==z.get(key),(v,key,a,z)
 # Every check_setup endpoint must be a constant D, the asynchronous RX first
 # stage, or the generated-clock output. Nothing else is silently waived.
 m=load(b/'repaired/repaired.json')['modules']['minidemo'];audit=[]
 for p in sorted((b/'sta').glob('*/sta.log')):
  block=p.read_text().split('### CHECK_SETUP\n')[1].split('### ')[0]
  for line in block.splitlines():
   ep=line.strip()
   if not ep or ep.startswith('Warning:'):continue
   if ep=='spi_sck':reason='Generated-clock output; no data output delay'
   elif ep=='u_uart_rx_meta/D':reason='Asynchronous RX first stage only'
   else:
    name,pin=ep.rsplit('/',1);assert pin=='D'
    assert m['cells'][name]['connections'][pin][0] in ['0','1'],(v,ep)
    reason='Constant D; reset recovery/removal remains timed'
   audit.append({'log':str(p),'endpoint':ep,'reason':reason})
  for warning in [s for s in p.read_text().splitlines() if 'Warning:' in s]:
   assert re.fullmatch(r'Warning: There is 1 output port missing set_output_delay\.|Warning: There are \d+ unconstrained endpoints\.',warning),(v,warning)
 (b/'constraint_audit.json').write_text(json.dumps(audit,indent=2)+'\n')
 def stats(path):
  d=load(path);d=d.get('design',d['modules']['\\minidemo'])
  return {'area':d['area'],'cells':d['num_cells']-d['num_cells_by_type'].get('$scopeinfo',0)}
 sta=[r for r in nominal if r['mode']=='sta'];hello=sims['rtl']['rows'][0]
 summaries[v]={'mapped':stats(b/'synth/stats.json'),'repaired':stats(b/'repaired/stats.json'),
  'setup_100_ns':min(r['checks']['SETUP']['worst_slack_ns'] for r in sta),'hold_ns':min(r['checks']['HOLD']['worst_slack_ns'] for r in sta),
  'setup_125_ns':min(r['checks']['SETUP']['worst_slack_ns'] for r in timing if r['mode']=='sta' and r['period_ns']==8),
  'passing_mhz':limits['results'][0]['mhz'],'failing_mhz':limits['results'][1]['mhz'],
  'hello_cycles':hello['uart_complete_cycle'],'test_cycles':hello['cycles'],
  'simulation_cases':len(sims['rtl']['rows'])+len(sims['gate']['rows']),
  'hold_buffers':sum(x.get('stages',0) for x in load(b/'repaired/repairs.json'))}
 fp=b/'equivalence/result.json'
 if fp.exists():
  e=load(fp);check(e['files']);formal[v]={k:e[k] for k in ['result','points','scope']}
 else:
  ap=b/'equivalence/attempt.json'
  if ap.exists():attempt=load(ap);check(attempt['files'])
  else:
   evidence=list((b/'equivalence').glob('prove.*'))
   attempt={'result':'INCOMPLETE' if evidence else 'NOT_ATTEMPTED','files':{str(p):sha(p) for p in evidence}}
  formal[v]={'result':'NOT_ATTEMPTED' if attempt['result']=='NOT_ATTEMPTED' else 'NOT_PROVEN','scope':'No completed whole-SoC temporal-induction proof is available; no claim of full SoC formal equivalence.','attempt':attempt}
 records[v]={'inputs':inp,'repair_check':repair,'simulations':sims,'limits':limits,'constraint_audit':audit,'formal':formal[v]}
# Revalidate the already completed independent IP acceptance, without changing
# the IP files or representing those prior runs as newly rerun simulations.
uart=load(ROOT/'ip/uart/build/manifest.json');check({str(ROOT/'ip/uart'/p):d for p,d in uart['runtime_hashes'].items()});check({str(ROOT/p):d for p,d in uart['original_source_hashes'].items()})
flash=load(ROOT/'ip/spi_flash/build/manifest.json');check({str(ROOT/'ip/spi_flash'/p):d for p,d in flash['rtl_and_verification_sources'].items()})
assert flash['preserved_fast_reader_sha256']==sha(ROOT/'rtl/spi_fast/spi_flash.v')
for p,d in flash['preserved_old_ip_sha256'].items():assert sha(ROOT/'rtl/vendor/old_ip/spi/rtl'/p)==d
prior={'uart_manifest':sha(ROOT/'ip/uart/build/manifest.json'),'flash_manifest':sha(ROOT/'ip/spi_flash/build/manifest.json'),'result':'Existing standalone acceptance hashes valid; not rerun in this SoC task'}
(BUILD/'summary.json').write_text(json.dumps(summaries,indent=2)+'\n')
(BUILD/'manifest.json').write_text(json.dumps({'variants':records,'standalone_acceptance':prior,'summary':summaries,'scripts':{str(p):sha(p) for p in HERE.glob('*.py')}},indent=2)+'\n')

def render_configurations(summaries, records):
 names={'all_oldip':'old_ip外设配置','baseline':'spi_fast配置','uart_opt':'uart_opt配置','general':'通用Flash配置'}
 parts=['# SoC配置验证记录', '',
 '每个配置使用同一简单CPU和APB适配器，无RAM、cache或MemBridge。',
 '接口和运行方式见 [README.md](README.md)。本文件按配置记录已验证参数。', '',
 '## 评估条件', '',
 '使用CX55 H7CR、Yosys和OpenSTA。TT映射目标10ns，七角检查，setup/hold不确定度',
 '0.20/0.10ns，输出负载50fF，max transition 0.75ns。面积包含输出驱动和hold缓冲。',
 '综合约束使用理想时钟；STA传播映射时钟单元。无CTS、SPEF、PAD、SI或OCV。',
 '频率通过点属于当前网表和约束的预布局筛查，不能作为流片保证。', '']
 for v,s in summaries.items():
  legacy=v=='all_oldip';rec=records[v]
  parts+=['## '+names[v], '', '`'+v+'`：'+('原old_ip UART和原old_ip SPI/Flash。' if legacy else '原old_ip UART和spi_fast。' if v=='baseline' else 'uart_opt_uart_apb和spi_fast。' if v=='uart_opt' else 'uart_opt_uart_apb和spi_flash_ip。'), '']
  if legacy:
   parts+=['保守配置SYS50MHz/SCK25MHz、UART DIV=27。50MHz最差setup为'+f"{s['setup_50_ns']:+.4f}"+'ns。',
    '100MHz最差setup为'+f"{s['setup_100_ns']:+.4f}"+'ns，不通过；关键路径为MISO到SPI接收寄存器。',
    '映射读使用0x03，当前N25Q模型SCK上限54MHz；功能仿真通过不代表STA通过。']
  else:
   parts+=['推荐SYS100MHz、映射读SCK50MHz、UART DIV=54，约115741 baud。',
    '100MHz最差setup为'+f"{s['setup_100_ns']:+.4f}"+'ns。']
  if v=='general':parts+=['命令DIV=1，SCK25MHz。CSR位于0x10000100..0x100001ff，仅接受对齐LW/SW。',
    '默认READ_CFG=0x00080B05、TIMING=0x00080100。外部SDC适用于Mode0/MSB first。',
    '125MHz最差setup为'+f"{s['setup_125_ns']:+.4f}"+'ns，不通过。']
  parts+=['', '| 参数 | 当前记录 |','|---|---:|',
   f"| Liberty cell area | {s['repaired']['area']:.2f} |",f"| 单元数 | {s['repaired']['cells']} |",
   f"| 最差hold | {s['hold_ns']:+.4f} ns |",f"| 七角时序通过点 | {s['passing_mhz']:.2f} MHz |",
   f"| 相邻失败点 | {s['failing_mhz']:.2f} MHz |",f"| hello完成采样 | {s['hello_cycles']} SYS周期 |",
   f"| RTL和门级验收用例 | {s['simulation_cases']} |",'']
  parts+=['原始数据、综合网表和端点审计位于 `build/'+v+'/`。', '']
 parts+=['## 功能验收与证明范围','',
  'CPU实际执行Flash程序，检查完整串口输出、修改Flash数据、UART寄存器、外部接收、',
  '内部回环、传输中复位，以及错误输出、地址、超时和缺失镜像。general配置检查Flash',
  'CSR读写、宽度和保留地址；all_oldip配置另检查0x03超速拒绝。RTL和门级周期及输出一致。',
  '兼容性回归统一使用UART DIV=54；SYS50MHz时约57870 baud。门级为功能模型，无SDF。', '',
  '逐连接检查和Liberty SAT证明覆盖输出/hold缓冲及同功能驱动单元替换。','']
 for v in summaries:
  result=records[v]['formal']['result']
  parts.append('- '+names[v]+'的整机顺序等价状态：'+result+'。')
 parts+=['', 'NOT_PROVEN或NOT_ATTEMPTED均不计为已完成证明。独立UART及通用Flash的完整模型',
  '覆盖和映射等价见各IP的VALIDATION.md；现有结果经源文件和产物哈希审计。', '',
  '## 约束与系统边界','',
  'reset保持CPU同步复位及外设recovery/removal检查，要求外部提供干净同步信号。',
  'UART只有异步输入到首级D为false-path；同步级间正常检查。常量D和生成时钟输出',
  '由端点审计单独识别，不允许遗漏动态数据路径。约50ps hold余量须在CTS/布线后复核。',
  'spi_fast与general的有效采样边沿、CS行为按各自RTL建模；old_ip单独使用上升沿',
  '生成SCK和单周期MISO约束。general的两条归属选择到MOSI路径仅在CS空闲时变化，',
  '选择到CS及内部状态路径仍检查。', '',
  '顶层只引出CS0，UART/Flash IRQ未接CPU。general具有完整命令引擎，但系统没有RAM，',
  '不能在同一Flash执行代码时占用它发编程/擦除命令；此用法需要独立执行存储器。',
  '其余配置只开放Flash映射读和UART，不开放通用SPI CSR。', '',
  '完整输入哈希、原始用例、时序和独立IP验收引用见 `build/manifest.json`。', '']
 return '\n'.join(parts)

(HERE/'REPORT.md').write_text(render_configurations(summaries,records))
print('SOC_REPORT_PASS configs',len(summaries))
