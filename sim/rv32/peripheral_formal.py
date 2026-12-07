#!/usr/bin/env python3
"""Prove timer and bus behavior against the unsegmented reference peripheral.

UART/Flash/I2C/PLIC RTL is unchanged. Its identical instance connections are checked,
then return values are replaced by shared unconstrained signals. Every signal
sent to these instances is asserted equal, so no peripheral response or wait
pattern is excluded by this abstraction.
"""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import formal_bin

import hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/rv32_soc/peripheral_formal'
TOOLS=Path(str(formal_bin()))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    sources=[ROOT/'sim/rv32/peripherals_reference.sv',ROOT/'rtl/rv32_peripherals.sv',ROOT/'rtl/rv32_mtime.sv',Path(__file__).resolve()]
    hashes={str(p):sha(p) for p in sources}
    instances=[]
    for name,path in zip(['reference','actual'],sources[:2]):
        source=path.read_text()
        assert source.count('module rv32_peripherals (')==1
        source=source.replace('module rv32_peripherals (','module periph_'+name+''' (
    input wire [31:0] oracle_uart_data,oracle_flash_data,oracle_i2c_data,oracle_plic_data,oracle_gpio_data,oracle_gptimer_data,oracle_pwm_data,oracle_wdg_data,
    input wire oracle_uart_ready,oracle_flash_ready,oracle_flash_error,oracle_i2c_ready,oracle_i2c_error,oracle_plic_ready,oracle_plic_error,oracle_plic_irq,oracle_gpio_ready,oracle_gpio_error,oracle_gptimer_ready,oracle_gptimer_error,oracle_pwm_ready,oracle_pwm_error,oracle_wdg_ready,oracle_wdg_error,oracle_wdg_req,
    output wire [79:0] observed_controls,
    output wire [139:0] observed_state,
''')
        start=source.index('    uart_opt_uart_apb_irq uart (');end=source.index('    always_ff @(posedge clk)',start)
        instances.append(source[start:end])
        replacement='''
    assign uart_data=oracle_uart_data;assign flash_data=oracle_flash_data;
    assign uart_ready=oracle_uart_ready;assign flash_ready=oracle_flash_ready;
    assign flash_error=oracle_flash_error;assign i2c_error=oracle_i2c_error;
    assign i2c_data=oracle_i2c_data;assign i2c_ready=oracle_i2c_ready;
    assign gptimer_data=oracle_gptimer_data;assign gptimer_ready=oracle_gptimer_ready;assign gptimer_error=oracle_gptimer_error;assign gptimer_irq=0;
    assign wdg_data=oracle_wdg_data;assign wdg_ready=oracle_wdg_ready;assign wdg_error=oracle_wdg_error;assign wdg_reset_req=oracle_wdg_req;
    assign pwm_data=oracle_pwm_data;assign pwm_ready=oracle_pwm_ready;assign pwm_error=oracle_pwm_error;assign pwm_irq=0;assign pwm_out=0;
    assign gpio_data=oracle_gpio_data;assign gpio_ready=oracle_gpio_ready;assign gpio_error=oracle_gpio_error;
    assign gpio_o=0;assign gpio_oe=0;assign gpio_irq=0;assign unused_gpio_alt=0;
    assign plic_data=oracle_plic_data;assign plic_ready=oracle_plic_ready;assign plic_error=oracle_plic_error;assign plic_irq=oracle_plic_irq;
    assign i2c_scl_release=1;assign i2c_sda_release=1;assign i2c_irq=0;
    assign unused_i2c_scl=0;assign unused_i2c_sda=0;
    assign uart_tx=0;assign uart_irq=0;assign spi_sck=0;assign spi_mosi=0;
    assign flash_cs=0;assign unused_flash_irq=0;
    assign observed_controls={active,penable,uart_select,flash_select,i2c_select,plic_select,gpio_select,gptimer_select,pwm_select,write_access,strobes,address,write_data,wdg_select,reset_select};
    assign observed_state={mtime,mtimecmp,state,msip,timer_select,i2c_select,plic_select,gpio_select,gptimer_select,pwm_select,wdg_select,reset_select,rsp_error};
'''
        notification=source[source.index('    wire plic_irq;'):source.index('    ecos_plic')]
        (OUT/(name+'.sv')).write_text(source[:start]+notification+replacement+source[end:])
    assert instances[0]==instances[1],'UART/Flash/I2C/PLIC/GPIO/Timer/PWM instances or their connections changed'
    harness='''module peripheral_formal(input clk);
(* anyseq *) reg reset,req_valid,req_write,req_fetch,rsp_ready,uart_rx,spi_miso,i2c_scl_i,i2c_sda_i;
(* anyseq *) reg [31:0] req_addr,req_wdata,oracle_gpio_data,oracle_gptimer_data,oracle_pwm_data,oracle_wdg_data,oracle_uart_data,oracle_flash_data,oracle_i2c_data,oracle_plic_data;
(* anyseq *) reg [7:0] gpio_i;
(* anyseq *) reg [2:0] reset_cause;
wire [2:0] reset_cause_clear[2];wire [1:0] wdg_reset_req,software_reset_req;
wire [7:0] gpio_o[2],gpio_oe[2];
(* anyseq *) reg [3:0] req_wstrb,req_rmask;
(* anyseq *) reg oracle_uart_ready,oracle_flash_ready,oracle_flash_error,oracle_i2c_ready,oracle_i2c_error,oracle_plic_ready,oracle_plic_error,oracle_plic_irq,oracle_gpio_ready,oracle_gpio_error,oracle_gptimer_ready,oracle_gptimer_error,oracle_pwm_ready,oracle_pwm_error,oracle_wdg_ready,oracle_wdg_error,oracle_wdg_req;
wire [1:0] req_ready,rsp_valid,rsp_error,uart_tx,uart_irq,timer_irq,software_irq,spi_cs_n,spi_sck,spi_mosi,i2c_scl_release,i2c_sda_release,i2c_irq,external_irq;
wire [31:0] rsp_rdata[2];wire [79:0] observed_controls[2];wire [139:0] observed_state[2];
reg initialized=0;
always @(posedge clk)begin
 initialized<=1;if(!initialized)assume(reset);
 if(initialized)begin
  assert(reset_cause_clear[0]==reset_cause_clear[1]);assert(software_reset_req[0]==software_reset_req[1]);
  assert(observed_state[0]==observed_state[1]);
  assert(req_ready[0]==req_ready[1]);assert(rsp_valid[0]==rsp_valid[1]);
  assert(external_irq[0]==external_irq[1]);assert(gpio_o[0]==gpio_o[1]);assert(gpio_oe[0]==gpio_oe[1]);
  if(!$past(reset) && !reset)assert(external_irq[1]==$past(oracle_plic_irq));
  assert(timer_irq[0]==timer_irq[1]);assert(software_irq[0]==software_irq[1]);
  assert(observed_controls[0]==observed_controls[1]);
  if(rsp_valid[0])begin assert(rsp_error[0]==rsp_error[1]);assert(rsp_rdata[0]==rsp_rdata[1]);end
  cover(rsp_valid[1] && rsp_error[1]);
  cover(rsp_valid[1] && !rsp_error[1]);
  cover(timer_irq[1] && software_irq[1]);
  cover(rsp_valid[1] && !rsp_ready && $past(rsp_valid[1] && !rsp_ready));
 end
end
'''
    inputs=['reset_cause','oracle_wdg_data','oracle_wdg_ready','oracle_wdg_error','oracle_wdg_req','clk','reset','req_valid','req_addr','req_wdata','req_write','req_fetch','req_wstrb','req_rmask','rsp_ready','uart_rx','spi_miso','i2c_scl_i','i2c_sda_i','oracle_i2c_data','oracle_i2c_ready','oracle_i2c_error','oracle_plic_data','oracle_plic_ready','oracle_plic_error','oracle_plic_irq','oracle_gpio_data','oracle_gpio_ready','oracle_gpio_error','oracle_gptimer_data','oracle_gptimer_ready','oracle_gptimer_error','oracle_pwm_data','oracle_pwm_ready','oracle_pwm_error','gpio_i','oracle_uart_data','oracle_flash_data','oracle_uart_ready','oracle_flash_ready','oracle_flash_error']
    outputs=['reset_cause_clear','wdg_reset_req','software_reset_req','gpio_o','gpio_oe','req_ready','rsp_valid','rsp_error','uart_tx','uart_irq','timer_irq','software_irq','spi_cs_n','spi_sck','spi_mosi','i2c_scl_release','i2c_sda_release','i2c_irq','external_irq','rsp_rdata','observed_controls','observed_state']
    for i,name in enumerate(['reference','actual']):
        harness+=f'periph_{name} u{i}('+','.join([f'.{p}({p})' for p in inputs]+[f'.{p}({p}[{i}])' for p in outputs])+');\n'
    (OUT/'harness.sv').write_text(harness+'endmodule\n')
    files=[sources[2],OUT/'reference.sv',OUT/'actual.sv',OUT/'harness.sv']
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH'];rows=[]
    for mode in ['prove','cover']:
        job=OUT/(mode+'.sby');engine='smtbmc bitwuzla' if mode=='prove' else 'btor btormc'
        depth=12 if mode=='prove' else 24
        job.write_text(f'[options]\nmode {mode}\ndepth {depth}\ntimeout 300\n\n[engines]\n{engine}\n\n[script]\nread -formal '
            +' '.join(map(str,files))+'\nprep -top peripheral_formal\n\n[files]\n'+'\n'.join(map(str,files))+'\n')
        with job.with_suffix('.run.log').open('w') as log:
            result=subprocess.run(['sby','-f',str(job)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        directory=job.with_suffix('');status=(directory/'status').read_text().split()[0]
        for p in files:assert sha(directory/'src'/p.name)==sha(p)
        witnesses=[];model=None
        if status=='PASS':
            if mode=='prove':
                log=(directory/'logfile.txt').read_text()
                assert 'returned pass for basecase' in log and 'returned pass for induction' in log
                model=directory/'model/design_smt2.smt2'
                assert model.read_text().count('; yosys-smt2-assert ')==21
            else:
                model=directory/'model/design_btor.btor'
                for trace in sorted((directory/'engine_0').glob('trace*.wit')):
                    replay=subprocess.run([str(TOOLS/'btorsim'),'-c',str(model),str(trace)],text=True,capture_output=True,timeout=60)
                    assert replay.returncode==0,replay.stderr
                    witnesses.append({'property':trace.read_text().splitlines()[1],'sha256':sha(trace)})
                assert {w['property'] for w in witnesses}=={f'b{i}' for i in range(4)}
        row={'mode':mode,'status':status,'returncode':result.returncode,'model_sha256':sha(model) if model else None,'config_sha256':sha(job),'witnesses':witnesses}
        print('PERIPHERAL_FORMAL',json.dumps(row),flush=True);rows.append(row)
    assert hashes=={str(p):sha(p) for p in sources}
    (OUT/'results.json').write_text(json.dumps({'sources':hashes,'generated':{str(p):sha(p) for p in files},
        'uart_flash_instance_connections_identical':True,'checks':rows},indent=2)+'\n')
    assert all(r['status']=='PASS' and r['returncode']==0 for r in rows)


if __name__=='__main__':main()
