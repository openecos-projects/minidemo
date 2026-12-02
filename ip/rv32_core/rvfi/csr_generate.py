#!/usr/bin/env python3
"""Generate a CSR-observing RVFI wrapper without editing production RTL."""
import hashlib
import json
from pathlib import Path
import re
from generate import ROOT,generate

OUT=ROOT/'build/rv32_core/rvfi_csr'
RTL=ROOT/'ip/rv32_core/rtl'
CSRS=[('mstatus',0x300,32),('misa',0x301,32),('mie',0x304,32),('mtvec',0x305,32),
      ('mcounteren',0x306,32),('mstatush',0x310,32),('mcountinhibit',0x320,32),
      ('mscratch',0x340,32),('mepc',0x341,32),('mcause',0x342,32),('mtval',0x343,32),('mip',0x344,32),
      ('mcycle',0xb00,64),('minstret',0xb02,64),('mvendorid',0xf11,32),('marchid',0xf12,32),
      ('mimpid',0xf13,32),('mhartid',0xf14,32),('mconfigptr',0xf15,32)]
CSRS += [(f'mhpmevent{k}',0x320+k,32) for k in range(3,32)]
CSRS += [(f'mhpmcounter{k}',0xb00+k,64) for k in range(3,32)]


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def write(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists() or path.read_text()!=text:path.write_text(text)


def csr_bank():
    original=(RTL/'rv32_csr.sv').read_text()
    original=original.replace('module rv32_csr (','module rv32_csr_observed (',1)
    ports=''.join(f'    output wire [{width-1}:0] observe_{name},\n' for name,_,width in CSRS)
    original=original.replace('    input logic clk, reset,',ports+'    input logic clk, reset,',1)
    mux=original[original.index('    always_comb begin'):original.index('    always_ff')]
    observations=''
    for name,address,width in CSRS:
        if name in ['mcycle','minstret']:
            observations+=f'    assign observe_{name}={name};\n'
        else:
            # Specialize the actual read mux at a constant address, preserving
            # every case/default expression. There is no second CSR model here.
            observations+=f'    wire [11:0] addr_{name}=12\'h{address:03x};\n'
            observations+=f'    logic [31:0] read_{name};\n    logic illegal_{name};\n'
            renames={'read_addr':f'addr_{name}','read_data':f'read_{name}',
                     'illegal':f'illegal_{name}','access_write':"1'b0"}
            observations+=re.sub(r'\b(read_addr|read_data|illegal|access_write)\b',lambda m:renames[m[0]],mux)
            observations+=f'    assign observe_{name}='+ ("{32'b0," if width==64 else '')+f'read_{name}'+('}' if width==64 else '')+';\n'
    return original.replace('endmodule',observations+'endmodule',1),ports,observations


def observed_core():
    original=(RTL/'rv32_core.sv').read_text()
    ports=''.join(f'    output wire [{width-1}:0] rvfi_csr_{name}_{field},\n'
                  for name,_,width in CSRS for field in ['rmask','wmask','rdata','wdata'])
    text=original.replace('module rv32_core #','module rv32_core_csr_observed #',1)
    text=text.replace('    input logic clk, reset,',ports+'    input logic clk, reset,',1)
    # The native core spells these inputs on separate lines; insert at the
    # first input instead when the compact bank-style spelling is absent.
    if ports not in text:
        first=text.index('    input ');text=text[:first]+ports+text[first:]
    connection=''.join(f'        .observe_{name}(csr_live_{name}),\n' for name,_,_ in CSRS)
    assert text.count('rv32_csr csrs (')==1
    text=text.replace('rv32_csr csrs (','rv32_csr_observed csrs (\n'+connection,1)
    observation='''
    // Verification-only snapshots: the CSR read happens in EX, while state
    // changes and the native retirement packet are produced at MEM completion.
    wire csr_packet=trace_valid && !trace_interrupt;
    wire csr_explicit=m_fire && m_csr && !m_exception;
    wire csr_explicit_write=csr_explicit && m_csr_write;
'''
    for name,address,width in CSRS:
        select=f"m_insn[31:20]==12'h{address:03x}"
        if width==64:select+=f" || m_insn[31:20]==12'h{address+0x80:03x}"
        mask=f"{width}'h"+'f'*(width//4)
        observation+=f'''    wire [{width-1}:0] csr_live_{name};
    reg [{width-1}:0] csr_ex_{name},csr_pre_{name},csr_mask_{name};
    wire csr_select_{name}=csr_explicit && ({select});
    assign rvfi_csr_{name}_rmask=csr_packet ? {mask} : {width}'b0;
    assign rvfi_csr_{name}_wmask=csr_packet ? csr_mask_{name} : {width}'b0;
    assign rvfi_csr_{name}_rdata=csr_pre_{name};
'''
        if name=='mip':post=f'csr_pre_{name}'
        else:post=f'(csr_live_{name}&csr_mask_{name}) | (csr_pre_{name}&~csr_mask_{name})'
        observation+=f'    assign rvfi_csr_{name}_wdata={post};\n'
        implicit="trap_fire || (m_fire && m_mret && !m_exception)" if name=='mstatus' else 'trap_fire' if name in ['mepc','mcause','mtval'] else "1'b0"
        explicit_mask="(m_insn[27] ? 64'hffffffff00000000 : 64'h00000000ffffffff)" if width==64 else mask
        # mip is entirely externally driven; software writes are ignored.
        if name=='mip':explicit_mask="32'b0"
        observation+=f'''    always @(posedge clk)begin
        if(reset)begin csr_mask_{name}<=0;csr_pre_{name}<=0;csr_ex_{name}<=0;end
        else begin
            if(x_fire && x_csr)csr_ex_{name}<=csr_live_{name};
            if(m_fire)begin
                csr_pre_{name}<=csr_select_{name} ? csr_ex_{name} : csr_live_{name};
                csr_mask_{name}<=({implicit}) ? {mask} :
                    (csr_select_{name} && csr_explicit_write) ? {explicit_mask} : {width}'b0;
            end
        end
    end
'''
    text=text.replace('endmodule',observation+'endmodule',1)
    # Removing only the documented observation additions restores all native
    # functional statements exactly, including all CSR timing and write paths.
    restored=text.replace(ports,'',1).replace(observation,'',1).replace(connection,'',1)
    restored=restored.replace('module rv32_core_csr_observed #','module rv32_core #',1)
    restored=restored.replace('rv32_csr_observed csrs (\n','rv32_csr csrs (',1)
    assert restored==original
    return text,ports,observation


def generate_csr():
    base=generate().read_text()
    bank,bank_ports,bank_observations=csr_bank()
    core,core_ports,core_observations=observed_core()
    original=(RTL/'rv32_csr.sv').read_text()
    restored=bank.replace(bank_ports,'',1).replace(bank_observations,'',1).replace('module rv32_csr_observed (','module rv32_csr (',1)
    assert restored==original
    wrapper=base.replace('module rv32_checked','module rv32_csr_checked',1)
    wrapper=wrapper.replace('    input ',core_ports+'    input ',1)
    wrapper=wrapper.replace('rv32_core #','rv32_core_csr_observed #',1)
    wrapper=wrapper.replace('    rv32_rvfi_check rvfi_checker(.*);',
                            '    rv32_rvfi_check rvfi_checker(.*);\n    rv32_csr_check csr_checker(.*);',1)
    checker=(Path(__file__).with_name('csr_check.sv.in')).read_text()
    checker_ports=',\n'.join(f'    input wire [{width-1}:0] rvfi_csr_{name}_{field}'
        for name,_,width in CSRS for field in ['rmask','wmask','rdata','wdata'])
    bindings='';initial=''
    for index,(name,address,width) in enumerate(CSRS):
        bindings+=f"    assign address[{index}]=12'h{address:03x};\n"
        bindings+=f"    assign fullmask[{index}]=64'h"+('ffffffffffffffff' if width==64 else '00000000ffffffff')+';\n'
        for field in ['rdata','wdata','rmask','wmask']:
            value=f'rvfi_csr_{name}_{field}'
            if width==32:value="{32'b0,"+value+'}'
            bindings+=f'    assign {field}[{index}]={value};\n'
        value={0x300:0x1800,0x301:0x40001104,0xf13:1}.get(address,0)
        initial+=f"            shadow[{index}]<=64'h{value:016x};\n"
    substitutions=dict(PORTS=checker_ports,COUNT=str(len(CSRS)),BINDINGS=bindings,RESET=initial)
    substitutions.update({name.upper():str(index) for index,(name,_,_) in enumerate(CSRS)})
    checker=re.sub(r'@@(\w+)@@',lambda m:substitutions[m[1]],checker)
    files={OUT/'rv32_csr_observed.sv':bank,OUT/'rv32_core_csr_observed.sv':core,
           OUT/'rv32_csr_checked.sv':wrapper,OUT/'rv32_csr_check.sv':checker}
    for path,content in files.items():write(path,content)
    write(OUT/'include/Vrv32_core.h','#include "Vrv32_csr_checked.h"\nusing Vrv32_core=Vrv32_csr_checked;\n')
    manifest=dict(sources={str(p):sha(p) for p in [RTL/'rv32_csr.sv',RTL/'rv32_core.sv',Path(__file__).resolve(),
        ROOT/'ip/rv32_core/rvfi/generate.py',ROOT/'ip/rv32_core/rvfi/rv32_rvfi.sv',
        Path(__file__).with_name('csr_check.sv.in')]},
        generated={str(p):sha(p) for p in files},csrs=CSRS,functional_source_restored_exactly=True)
    write(OUT/'observations.json',json.dumps(manifest,indent=2)+'\n')
    return files


if __name__=='__main__':generate_csr()
