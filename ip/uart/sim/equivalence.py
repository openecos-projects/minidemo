#!/usr/bin/env python3
"""Sequential equivalence to preserved legacy core plus documented TX, FIFO and receive status fixes."""
import hashlib,json,pathlib,re,subprocess
from reference_fixes import fix_fifo, normalize_receiver, fix_receive_status
P=pathlib.Path(__file__).resolve().parents[1];O=P/'build/equivalence';O.mkdir(parents=True,exist_ok=True)
ref=O/'reference';ref.mkdir(exist_ok=True)
for f in (P/'baseline/rtl').glob('*'):
 s=f.read_text()
 if f.name=='uart_regs.v':
  s=fix_receive_status(s)
  needle='uart_ref_uart_transmitter transmitter(clk, wb_rst_i, lcr, tf_push, wb_dat_i, enable, serial_out, tstate, tf_count, tx_reset, lsr_mask);'
  assert needle in s
  s=s.replace(needle,'''reg [7:0] tx_write_data;
always @(posedge clk or posedge wb_rst_i)
    if(wb_rst_i) tx_write_data<=0;
    else if(wb_we_i && wb_addr_i==`UART_REG_TR && !dlab) tx_write_data<=wb_dat_i;
uart_ref_uart_transmitter transmitter(clk, wb_rst_i, lcr, tf_push, tx_write_data, enable, serial_out, tstate, tf_count, tx_reset, lsr_mask);
// Proof-only observations: no change to baseline transition behavior.
(* keep *) wire dlc_zero=(dlc==0);
(* keep *) wire [2:0] dlc_borrow={dlc[11:0]==0,dlc[7:0]==0,dlc[3:0]==0};''')
 if f.name=='uart_receiver.v':s=normalize_receiver(s)
 if f.name in ('uart_tfifo.v','uart_rfifo.v'):
  s=fix_fifo(s)
 (ref/f.name).write_text(s)
def source(d):return [p for p in sorted(d.glob('*')) if p.name not in ('uart_defines.v','uart_apb.v')]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
inputs=[*sorted((P/'rtl').glob('*')),*sorted((P/'baseline/rtl').glob('*')),pathlib.Path(__file__),P/'sim/reference_fixes.py']
snapshot={str(p):sha(p) for p in inputs}
script=''
for src,name in ((ref,'gold'),(P/'rtl','gate')):
 script+=f'read_verilog -sv -I{src} '+' '.join(map(str,source(src)))+f'''
hierarchy -check -top uart_ip -chparam EXTERNAL_MODEM 1
synth -flatten -top uart_ip -noabc
clk2fflogic
opt_clean
rename uart_ip {name}
design -stash {name}
'''
script+='''design -copy-from gold -as gold gold
design -copy-from gate -as gate gate
equiv_make gold gate equiv
hierarchy -top equiv
equiv_simple
equiv_induct -seq 8
equiv_status -assert
'''
(O/'prove.ys').write_text(script)
with (O/'prove.log').open('w') as log:r=subprocess.run(['yosys','-Q','-T','-s',str(O/'prove.ys')],stdout=log,stderr=subprocess.STDOUT,timeout=300)
log=(O/'prove.log').read_text();assert not r.returncode and 'Equivalence successfully proven!' in log,log[-4000:]
m=re.search(r'Of those cells (\d+) are proven and 0 are unproven',log);assert m
assert snapshot=={str(p):sha(p) for p in inputs}
(O/'result.json').write_text(json.dumps({'files':snapshot,'result':'PASS','points':int(m[1]),'scope':'Original effective UART plus documented TX-byte capture and FIFO boundary/receive status fixes vs optimized RTL; generic Yosys frontend trusted.'},indent=2)+'\n')
print('LEGACY_EQUIVALENCE_PASS points='+m[1])
