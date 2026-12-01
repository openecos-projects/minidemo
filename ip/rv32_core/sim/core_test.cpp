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
    if(argc!=4) {std::cerr<<"core_test image.bin seed wait_mode\n";return 2;}
    Verilated::commandArgs(argc,argv);
    uint32_t rng=std::stoul(argv[2]); if(!rng)rng=1;
    bool waits=std::stoi(argv[3]);
    Reference ref;
    std::ifstream input(argv[1],std::ios::binary);
    if(!input)throw std::runtime_error("missing image");
    input.read(reinterpret_cast<char*>(ref.memory.data()),MEM_SIZE);
    std::vector<uint8_t> memory=ref.memory;
    processor_t spike(ref.config.isa,ref.config.priv,&ref.config,&ref,0,false,nullptr,std::cerr);
    ref.harts[0]=&spike;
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
                if(d.trace_insn!=readword(ref.memory,d.trace_pc)) fail("reference instruction",cycle);
                if(d.trace_rs1_data!=(uint32_t)spike.get_state()->XPR[d.trace_rs1] ||
                   d.trace_rs2_data!=(uint32_t)spike.get_state()->XPR[d.trace_rs2]) fail("source register",cycle);
                if(d.trace_trap) {
                    // S1 has a diagnostic trap vector but no machine CSR implementation.
                    // Normal completion uses EBREAK; other traps fail this legal-program regression.
                    if(d.trace_insn!=0x00100073 || d.trace_cause!=3 || d.trace_tval!=d.trace_pc)
                        fail("unexpected trap",cycle);
                    if(!effects.empty())fail("unretired data side effect",cycle);
                    if(memory!=ref.memory)fail("final memory differs",cycle);
                    std::printf("CORE_PASS image=%s seed=%s waits=%d cycles=%u retired=%llu IPC=%.4f\n",
                        argv[1],argv[2],waits,cycle,(unsigned long long)retired,double(retired)/(cycle-3));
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
                if(d.trace_rd) dut_regs[d.trace_rd]=d.trace_rd_data;
                // All registers are explicitly initialized by the generated program.
                for(unsigned reg=0;reg<32;++reg)
                    if(dut_regs[reg]!=(uint32_t)spike.get_state()->XPR[reg])fail("architectural register x"+std::to_string(reg),cycle);
                ++retired;
            }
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
