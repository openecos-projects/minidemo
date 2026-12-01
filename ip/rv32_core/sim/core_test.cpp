#include "Vrv32_core.h"
#include "verilated.h"
#include "processor.h"
#include "simif.h"
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <fstream>
#include <iostream>
#include <map>
#include <stdexcept>
#include <vector>

constexpr uint32_t BASE=0x80000000u;
constexpr size_t MEM_SIZE=256*1024;
static uint32_t random32(uint32_t &s) {s^=s<<13;s^=s>>17;s^=s<<5;return s;}
struct Reference: simif_t {
    cfg_t config;
    std::vector<uint8_t> memory;
    std::map<size_t,processor_t*> harts;
    Reference(): memory(MEM_SIZE) {
        config.isa="RV32I_Zicsr_Zifencei";config.priv="M";
        config.pmpregions=0;config.hartids={0};
        config.mem_layout={mem_cfg_t(BASE,MEM_SIZE)};
    }
    char* addr_to_mem(reg_t address) override {
        if(address>=BASE && address<BASE+MEM_SIZE) return reinterpret_cast<char*>(memory.data()+address-BASE);
        return nullptr;
    }
    bool mmio_load(reg_t,size_t,uint8_t*) override {return false;}
    bool mmio_store(reg_t,size_t,const uint8_t*) override {return false;}
    void proc_reset(unsigned) override {}
    const cfg_t& get_cfg() const override {return config;}
    const std::map<size_t,processor_t*>& get_harts() const override {return harts;}
    const char* get_symbol(uint64_t) override {return nullptr;}
};
struct Transaction {
    uint32_t addr=0,data=0,mask=0;
    bool write=false,error=false;
    unsigned delay=0;
};
static uint32_t readword(const std::vector<uint8_t>& memory,uint32_t address) {
    uint32_t result;std::memcpy(&result,memory.data()+address-BASE,4);return result;
}

int main(int argc,char**argv) {
    if(argc!=7) {std::cerr<<"core_test image.bin seed wait_mode expected_trap_cause continue_traps irq_mode\n";return 2;}
    Verilated::commandArgs(argc,argv);
    uint32_t rng=std::stoul(argv[2]); if(!rng)rng=1;
    bool waits=std::stoi(argv[3]);
    uint32_t expected_cause=std::stoul(argv[4]);
    bool continue_traps=std::stoi(argv[5]);
    bool irq_mode=std::stoi(argv[6]);
    uint32_t irq_levels=0,irq_events=0;
    Reference ref;
    std::ifstream input(argv[1],std::ios::binary);
    if(!input)throw std::runtime_error("missing image");
    input.read(reinterpret_cast<char*>(ref.memory.data()),MEM_SIZE);
    std::vector<uint8_t> memory=ref.memory;
    processor_t spike(ref.config.isa,ref.config.priv,&ref.config,&ref,0,false,nullptr,std::cerr);
    ref.harts[0]=&spike;
    // Implementation-defined WARL configuration: this M-only core supports
    // inhibiting both machine counters without exposing Zicntr user aliases.
    // Stock Spike otherwise makes this register read-only zero without Zicntr.
    auto count_inhibit=std::make_shared<masked_csr_t>(&spike,0x320,5,0);
    spike.get_state()->mcountinhibit=count_inhibit;
    spike.get_state()->add_csr(0x320,count_inhibit);
    spike.get_state()->pc=BASE;
    Vrv32_core d;
    bool ipending=false,dpending=false,iheld=false,dheld=false;
    uint32_t held_iaddr=0; Transaction it,dt,held_d;
    std::deque<Transaction> effects;
    uint64_t retired=0;
    std::array<uint32_t,32> dut_regs{};
    auto fail=[&](const std::string&why,unsigned cycle) {
        std::cerr<<"CORE_FAIL "<<why<<" cycle="<<cycle<<" retired="<<retired
                 <<" pc="<<std::hex<<d.trace_pc<<" insn="<<d.trace_insn<<std::dec<<"\n";
        std::exit(1);
    };
    for(unsigned cycle=0;cycle<2000000;++cycle) {
        d.clk=0;d.reset=cycle<3;
        if(irq_mode && cycle>=150 && cycle<1800 && cycle%150==0) irq_levels|=0x888;
        d.irq_external=(irq_levels>>11)&1;d.irq_timer=(irq_levels>>7)&1;d.irq_software=(irq_levels>>3)&1;
        uint32_t r=random32(rng);
        d.i_rsp_valid=!d.reset && ipending && it.delay==0;
        d.i_rsp_data=it.data;d.i_rsp_error=it.error;
        d.d_rsp_valid=!d.reset && dpending && dt.delay==0;
        d.d_rsp_data=dt.data;d.d_rsp_error=dt.error;
        d.i_req_ready=(!ipending || d.i_rsp_valid) && (!waits || (r&3)!=0);
        d.d_req_ready=(!dpending || d.d_rsp_valid) && (!waits || (r&12)!=0);
        d.eval();
        if(d.reset) {ipending=false;dpending=false;iheld=false;dheld=false;}
        else {
            if(iheld && (!d.i_req_valid || d.i_req_addr!=held_iaddr)) fail("unstable instruction request",cycle);
            if(dheld && (!d.d_req_valid || d.d_req_addr!=held_d.addr || d.d_req_write!=held_d.write ||
                d.d_req_wdata!=held_d.data || d.d_req_wstrb!=held_d.mask)) fail("unstable data request",cycle);
            if(d.trace_valid) {
                if(d.trace_order!=retired) fail("retirement order",cycle);
                if(d.trace_pc!=(uint32_t)spike.get_state()->pc) fail("reference PC",cycle);
                if(!d.trace_interrupt && d.trace_pc>=BASE && d.trace_pc<BASE+MEM_SIZE &&
                   d.trace_insn!=readword(ref.memory,d.trace_pc)) fail("reference instruction",cycle);
                if(d.trace_rs1_data!=(uint32_t)spike.get_state()->XPR[d.trace_rs1] ||
                   d.trace_rs2_data!=(uint32_t)spike.get_state()->XPR[d.trace_rs2]) fail("source register",cycle);
                if(d.trace_trap) {
                    // Compare the diagnostic trap event with Spike; machine CSR
                    // storage/return will be checked after S2 implementation.
                    if(d.trace_interrupt) {
                        uint32_t eligible=irq_levels & uint32_t(spike.get_csr(0x304));
                        uint32_t cause=eligible&0x800 ? 11 : eligible&8 ? 3 : 7;
                        if(!eligible || !(spike.get_csr(0x300)&8) || d.trace_cause!=(0x80000000u|cause))
                            fail("interrupt enable/priority",cycle);
                        // Deliver external events at the core's chosen precise
                        // boundary, after independently checking levels/priority.
                        spike.get_state()->mip->backdoor_write_with_mask(0x888,irq_levels);
                        irq_levels &= ~(1u<<cause);++irq_events;
                    }
                    spike.step(1);
                    if(d.trace_interrupt)spike.get_state()->mip->backdoor_write_with_mask(0x888,0);
                    if((!continue_traps && d.trace_cause!=expected_cause) || d.trace_cause!=(uint32_t)spike.get_csr(0x342) ||
                       d.trace_tval!=(uint32_t)spike.get_csr(0x343) ||
                       d.trace_pc!=(uint32_t)spike.get_csr(0x341) ||
                       d.trace_next_pc!=(uint32_t)spike.get_state()->pc) fail("trap reference mismatch",cycle);
                    if(d.trace_cause==5 || d.trace_cause==7) {
                        if(effects.empty() || !effects.front().error ||
                           effects.front().addr!=(d.trace_tval & ~3u)) fail("faulting data transaction",cycle);
                        effects.pop_front();
                    }
                    if(!effects.empty())fail("unretired data side effect",cycle);
                    if(memory!=ref.memory)fail("final memory differs",cycle);
                    if(continue_traps && d.trace_cause!=3) {
                        ++retired;
                        // Continue cycle handling so accepted fetch requests are not lost.
                        goto trace_checked;
                    }
                    if(irq_mode && irq_events<3)fail("interrupt liveness/coverage",cycle);
                    std::printf("CORE_PASS image=%s seed=%s waits=%d cycles=%u retired=%llu IPC=%.4f\n",
                        argv[1],argv[2],waits,cycle,(unsigned long long)retired,double(retired)/(cycle-3));
                    if(irq_mode)std::printf("IRQ_PASS events=%u\n",irq_events);
                    d.final();return 0;
                }
                bool access=d.trace_mem_rmask || d.trace_mem_wmask;
                if(access) {
                    if(effects.empty())fail("missing data transaction",cycle);
                    Transaction e=effects.front();effects.pop_front();
                    if(e.error || e.addr!=d.trace_mem_addr || e.write!=(bool)d.trace_mem_wmask ||
                       (e.write && (e.mask!=d.trace_mem_wmask || e.data!=d.trace_mem_wdata)))
                        fail("data transaction differs from retirement",cycle);
                }
                spike.step(1);
                if(d.trace_next_pc!=(uint32_t)spike.get_state()->pc)fail("reference next PC",cycle);
                if(d.trace_mem_wmask) {
                    unsigned f3=(d.trace_insn>>12)&7;
                    int32_t offset=int32_t((d.trace_insn&0xfe000000)|((d.trace_insn>>7&31)<<20))>>20;
                    uint32_t address=d.trace_rs1_data+offset;
                    uint32_t mask=((1u<<(1u<<f3))-1)<<(address&3);
                    if(d.trace_mem_addr!=(address&~3u) || d.trace_mem_wmask!=mask) fail("store address/mask",cycle);
                    for(unsigned byte=0;byte<4;++byte)
                        if((mask&(1u<<byte)) && memory[(address&~3u)-BASE+byte]!=ref.memory[(address&~3u)-BASE+byte])
                            fail("store reference bytes",cycle);
                }
                if(d.trace_rd) dut_regs[d.trace_rd]=d.trace_rd_data;
                // All registers are explicitly initialized by the generated program.
                for(unsigned reg=0;reg<32;++reg)
                    if(dut_regs[reg]!=(uint32_t)spike.get_state()->XPR[reg]) {
                        std::fprintf(stderr,"register x%u DUT=%08x reference=%08x inhibit=%08x\n",reg,
                                     dut_regs[reg],(uint32_t)spike.get_state()->XPR[reg],(uint32_t)spike.get_csr(0x320));
                        fail("architectural register x"+std::to_string(reg),cycle);
                    }
                ++retired;
            }
trace_checked:
            if(d.i_rsp_valid && d.i_rsp_ready)ipending=false;
            if(d.d_rsp_valid && d.d_rsp_ready)dpending=false;
            iheld=d.i_req_valid && !d.i_req_ready;held_iaddr=d.i_req_addr;
            dheld=d.d_req_valid && !d.d_req_ready;
            held_d={d.d_req_addr,d.d_req_wdata,d.d_req_wstrb,(bool)d.d_req_write,false,0};
            if(ipending && it.delay)--it.delay;
            if(dpending && dt.delay)--dt.delay;
            if(d.i_req_valid && d.i_req_ready) {
                if(ipending)fail("multiple fetches accepted",cycle);
                ipending=true;it.addr=d.i_req_addr;
                it.error=it.addr<BASE || it.addr>=BASE+MEM_SIZE || (it.addr&3);
                it.data=it.error ? 0 : readword(memory,it.addr);
                it.delay=waits ? (random32(rng)%9) : 0;
            }
            if(d.d_req_valid && d.d_req_ready) {
                if(dpending)fail("multiple data requests",cycle);
                dpending=true;dt=held_d;
                dt.error=dt.addr<BASE || dt.addr>=BASE+MEM_SIZE || (dt.addr&3);
                if(!dt.error) {
                    if(dt.write) {
                        for(unsigned b=0;b<4;++b)
                            if(dt.mask&(1u<<b))memory[dt.addr-BASE+b]=uint8_t(dt.data>>(8*b));
                    }
                    if(!dt.write)dt.data=readword(memory,dt.addr);
                }
                effects.push_back(dt);
                dt.delay=waits ? (random32(rng)%13) : 0;
            }
        }
        d.clk=1;d.eval();
    }
    fail("timeout",2000000);
}
