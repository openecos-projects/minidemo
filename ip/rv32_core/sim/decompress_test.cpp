#include "Vrv32_decompress.h"
#include "verilated.h"
#include "reference.hpp"
#include "trap.h"
#include "mmu.h"
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <iostream>

// Execute every compressed encoding and its RTL expansion in independent Spike
// instances. This checks semantics, legality, register/memory effects and targets,
// without copying the decompressor's immediate/encoding equations into the test.
int main(int argc,char** argv) {
    Verilated::commandArgs(argc,argv);
    Reference a,b;
    processor_t compressed(a.config.isa,a.config.priv,&a.config,&a,0,false,nullptr,std::cerr);
    processor_t expanded(b.config.isa,b.config.priv,&b.config,&b,0,false,nullptr,std::cerr);
    a.harts[0]=&compressed;b.harts[0]=&expanded;
    Vrv32_decompress d;
    unsigned legal=0,illegal=0,checks=0;
    uint32_t rng=0x12345678;
    for(unsigned pattern=0;pattern<4;++pattern)for(unsigned encoding=0;encoding<65536;++encoding) {
        if((encoding&3)==3)continue;
        d.c=encoding;d.eval();
        auto fail=[&](const char* why) {
            std::fprintf(stderr,"DECOMPRESS_FAIL c=%04x expanded=%08x pattern=%u %s\n",encoding,d.expanded,pattern,why);
            std::exit(1);
        };
        for(unsigned reg=1;reg<32;++reg) {
            rng^=rng<<13;rng^=rng>>17;rng^=rng<<5;
            uint32_t value=pattern==0 ? BASE+reg*4 : pattern==1 ? 0 : pattern==2 ? 0xffffffffu : rng;
            compressed.get_state()->XPR.write(reg,int64_t(int32_t(value)));
            expanded.get_state()->XPR.write(reg,int64_t(int32_t(value)));
        }
        // The only valid load/store addresses are within this first KiB. The
        // random pattern also exercises misalignment and access-fault semantics.
        for(unsigned n=0;n<1024;++n)a.memory[n]=b.memory[n]=uint8_t(n*17+pattern);
        constexpr uint32_t pc=BASE+0x2002;
        uint32_t cnext=0,enext=0,ccause=~0u,ecause=~0u,ctval=0,etval=0;
        bool branch_taken=false;
        if((d.expanded&127)==0x63) {
            auto value=compressed.get_state()->XPR[(d.expanded>>15)&31];
            branch_taken=((d.expanded>>12)&7)==0 ? value==0 : value!=0;
        }
        uint32_t original=encoding, converted=d.expanded;
        std::memcpy(a.memory.data()+pc-BASE,&original,4);
        std::memcpy(b.memory.data()+pc-BASE,&converted,4);
        compressed.get_mmu()->flush_icache();expanded.get_mmu()->flush_icache();
        auto cf=compressed.get_mmu()->load_insn(pc),ef=expanded.get_mmu()->load_insn(pc);
        std::memset(a.memory.data()+pc-BASE,0,4);std::memset(b.memory.data()+pc-BASE,0,4);
        try {cnext=cf.func(&compressed,cf.insn,pc);}
        catch(trap_t& t) {ccause=t.cause();ctval=t.get_tval();}
        if(bool(d.illegal)!=(ccause==2))fail("legality differs from Spike");
        if(d.illegal) {++illegal;continue;}
        ++legal;
        try {enext=ef.func(&expanded,ef.insn,pc);}
        catch(trap_t& t) {ecause=t.cause();etval=t.get_tval();}
        if(ccause!=ecause || ctval!=etval)fail("exception differs");
        unsigned opcode=d.expanded&127;
        if(ccause==~0u) {
            if(opcode!=0x6f && opcode!=0x67 && !(opcode==0x63 && branch_taken))enext-=2;
            if(cnext!=enext)fail("next PC differs");
            unsigned rd=(d.expanded>>7)&31;
            if((opcode==0x6f || opcode==0x67) && rd)
                expanded.get_state()->XPR.write(rd,int64_t(int32_t(uint32_t(expanded.get_state()->XPR[rd])-2)));
        }
        for(unsigned reg=0;reg<32;++reg)
            if(uint32_t(compressed.get_state()->XPR[reg])!=uint32_t(expanded.get_state()->XPR[reg]))fail("register differs");
        if(a.memory!=b.memory)fail("memory differs");
        ++checks;
    }
    std::printf("DECOMPRESS_PASS encodings=49152 patterns=4 legal=%u illegal=%u semantic_checks=%u\n",legal,illegal,checks);
}
