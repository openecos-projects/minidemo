#include "Vrv32_align.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>

static uint32_t random32(uint32_t& s) {s^=s<<13;s^=s>>17;s^=s<<5;return s;}
static uint32_t word(uint32_t address,uint32_t seed) {
    uint32_t s=(address>>2)^seed^0x9e3779b9;return random32(s);
}
static bool error(uint32_t address) {return ((address>>2)%47)==13;}
int main(int argc,char** argv) {
    Verilated::commandArgs(argc,argv);
    uint64_t accepted=0,crossed=0,faulted=0,redirected=0;
    for(uint32_t seed=1;seed<=32;++seed) {
        Vrv32_align d;uint32_t rng=seed,pc=0x30000000,feed=pc;
        bool held=false;uint32_t held_pc=0,held_raw=0;bool held_error=false;
        for(unsigned cycle=0;cycle<50000;++cycle) {
            uint32_t r=random32(rng);
            d.clk=0;d.reset=cycle<3 || (cycle%8191)==0;
            d.redirect=!d.reset && (r%37)==0;d.redirect_pc=(random32(rng)&0x1fffe)+0x30000000;
            d.inst_ready=(r&3)!=0;d.word_valid=!d.reset && ((r>>3)&3)!=0;
            d.word_data=word(feed,seed);d.word_error=error(feed);d.eval();
            auto fail=[&](const char* why) {
                std::fprintf(stderr,"ALIGN_FAIL seed=%u cycle=%u pc=%08x %s\n",seed,cycle,pc,why);std::exit(1);
            };
            if(!d.reset && !d.redirect) {
                if(held && (!d.inst_valid || d.inst_pc!=held_pc || d.inst_error!=held_error ||
                            (!held_error && d.inst_raw!=held_raw)))fail("unstable instruction");
                if(d.inst_valid) {
                    uint32_t w=word(pc&~3u,seed),first=(pc&2) ? w>>16 : w&65535;
                    bool short_insn=(first&3)!=3,cross=(pc&2)&&!short_insn;
                    uint32_t raw=short_insn ? first : cross ? first|(word((pc&~3u)+4,seed)<<16) : w;
                    bool bad=error(pc&~3u)||(cross&&error((pc&~3u)+4));
                    if(d.inst_pc!=pc || d.inst_error!=bad)fail("PC/error");
                    if(!bad && (d.inst_raw!=raw || bool(d.inst_short)!=short_insn))fail("assembly");
                    if(bad && d.inst_fault_addr!=(error(pc&~3u) ? pc : pc+2))fail("fault address");
                    if(d.inst_ready) {++accepted;crossed+=cross;faulted+=bad;pc+=short_insn ? 2:4;}
                }
                held=d.inst_valid&&!d.inst_ready;held_pc=d.inst_pc;held_raw=d.inst_raw;held_error=d.inst_error;
                if(d.word_valid&&d.word_ready)feed+=4;
            } else {
                pc=d.reset ? 0x30000000 : d.redirect_pc;feed=pc&~3u;held=false;redirected+=d.redirect;
            }
            d.clk=1;d.eval();
        }
    }
    if(crossed<10000 || faulted<1000 || redirected<1000)return 1;
    std::printf("ALIGN_PASS cycles=1600000 instructions=%llu crossing=%llu faults=%llu redirects=%llu\n",
        (unsigned long long)accepted,(unsigned long long)crossed,(unsigned long long)faulted,(unsigned long long)redirected);
}
