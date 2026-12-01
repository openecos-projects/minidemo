#include "Vrv32_core.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

constexpr uint32_t BASE=0x80000000u,SIZE=16*1024*1024;
static uint32_t random32(uint32_t& s){s^=s<<13;s^=s>>17;s^=s<<5;return s;}
struct Request {uint32_t address=0,data=0,mask=0,read_mask=0;bool write=false,error=false;unsigned delay=0;};
int main(int argc,char** argv) {
    try {
        if(argc!=5)throw std::runtime_error("arch_test image.bin tohost seed wait_mode");
        Verilated::commandArgs(argc,argv);
        uint32_t tohost=std::stoul(argv[2],nullptr,0),rng=std::stoul(argv[3]);bool waits=std::stoi(argv[4]);
        if(tohost<BASE || tohost>BASE+SIZE-8 || (tohost&7))throw std::runtime_error("tohost address");
        std::vector<uint8_t> memory(SIZE);
        std::ifstream image(argv[1],std::ios::binary);if(!image)throw std::runtime_error("missing image");
        image.read(reinterpret_cast<char*>(memory.data()),SIZE);
        Vrv32_core d;Request ir,dr,held_d;bool ipending=false,dpending=false,ihold=false,dhold=false;
        uint32_t held_i=0;std::string output;uint64_t retired=0,traps=0;
        uint64_t mtime=0,mtimecmp=~uint64_t(0);
        uint32_t msip=0,external_irq=0;
        auto word=[&](uint32_t addr){uint32_t v;std::memcpy(&v,memory.data()+addr-BASE,4);return v;};
        auto check=[](bool condition,const char* message){if(!condition)throw std::runtime_error(message);};
        for(unsigned cycle=0;cycle<20000000;++cycle) {
            d.clk=0;d.reset=cycle<3;
            d.irq_external=external_irq&1;d.irq_timer=mtime>=mtimecmp;d.irq_software=msip&1;
            d.i_rsp_valid=!d.reset&&ipending&&!ir.delay;d.i_rsp_data=ir.data;d.i_rsp_error=ir.error;
            d.d_rsp_valid=!d.reset&&dpending&&!dr.delay;d.d_rsp_data=dr.data;d.d_rsp_error=dr.error;
            uint32_t r=random32(rng);
            d.i_req_ready=(!ipending||d.i_rsp_valid)&&(!waits||(r&3)!=0);
            d.d_req_ready=(!dpending||d.d_rsp_valid)&&(!waits||(r&12)!=0);
            d.eval();
            if(!d.reset) {
                ++mtime;
                if(ihold)check(d.i_req_valid&&d.i_req_addr==held_i,"unstable I request");
                if(dhold)check(d.d_req_valid&&d.d_req_addr==held_d.address&&d.d_req_write==held_d.write&&
                    d.d_req_wdata==held_d.data&&d.d_req_wstrb==held_d.mask&&d.d_req_rmask==held_d.read_mask,"unstable D request");
                if(d.trace_valid) {
                    check(d.trace_order==retired,"retirement order");++retired;traps+=d.trace_trap;
                    if(std::getenv("ECOS_ARCH_TRACE") && (retired<200 || (d.trace_trap&&traps<20)))
                        std::fprintf(stderr,"TRACE pc=%08x insn=%08x rd=%u value=%08x trap=%u cause=%u tval=%08x next=%08x\n",
                            d.trace_pc,d.trace_insn,d.trace_rd,d.trace_rd_data,d.trace_trap,d.trace_cause,d.trace_tval,d.trace_next_pc);
                    if(d.trace_mem_wmask&&d.trace_mem_addr==(tohost&~3u)) {
                        uint32_t status=word(tohost);
                        if(status) {
                            std::cout<<output;
                            check(status==1,"self-checking architectural test reported failure");
                            check(output.find("TEST PASSED")!=std::string::npos&&output.find("TEST FAILED")==std::string::npos,
                                  "missing or conflicting self-check summary");
                            std::printf("ACT_PASS image=%s cycles=%u retired=%llu traps=%llu waits=%d\n",argv[1],cycle,
                                (unsigned long long)retired,(unsigned long long)traps,waits);d.final();return 0;
                        }
                    }
                }
                if(d.i_rsp_valid&&d.i_rsp_ready)ipending=false;
                if(d.d_rsp_valid&&d.d_rsp_ready)dpending=false;
                ihold=d.i_req_valid&&!d.i_req_ready;held_i=d.i_req_addr;
                dhold=d.d_req_valid&&!d.d_req_ready;
                held_d={d.d_req_addr,d.d_req_wdata,d.d_req_wstrb,d.d_req_rmask,bool(d.d_req_write),false,0};
                if(ipending&&ir.delay)--ir.delay;
                if(dpending&&dr.delay)--dr.delay;
                if(d.i_req_valid&&d.i_req_ready) {
                    check(!ipending,"multiple I requests");check((d.i_req_addr&3)==0,"unaligned I bus");
                    ipending=true;ir.address=d.i_req_addr;ir.error=ir.address<BASE||ir.address>=BASE+SIZE;
                    ir.data=ir.error?0:word(ir.address);ir.delay=waits?random32(rng)%9:0;
                }
                if(d.d_req_valid&&d.d_req_ready) {
                    check(!dpending,"multiple D requests");check((d.d_req_addr&3)==0,"unaligned D bus");
                    dpending=true;dr=held_d;
                    dr.error=dr.address<BASE||dr.address>=BASE+SIZE;
                    if(dr.address==0x10000000&&dr.write&&dr.mask==1) {
                        output+=char(dr.data);dr.error=false;
                    } else if(dr.address==0x02000000 || dr.address==0x02004000 || dr.address==0x02004004 ||
                              dr.address==0x0200bff8 || dr.address==0x0200bffc || dr.address==0x0c000000) {
                        uint32_t old=dr.address==0x02000000 ? msip : dr.address==0x0c000000 ? external_irq :
                            dr.address==0x02004000 ? uint32_t(mtimecmp) : dr.address==0x02004004 ? uint32_t(mtimecmp>>32) :
                            dr.address==0x0200bff8 ? uint32_t(mtime) : uint32_t(mtime>>32);
                        uint32_t value=old;
                        if(dr.write)for(unsigned byte=0;byte<4;++byte)if(dr.mask&(1u<<byte))
                            value=(value&~(255u<<(byte*8)))|(dr.data&(255u<<(byte*8)));
                        if(dr.write)switch(dr.address) {
                            case 0x02000000:msip=value&1;break;
                            case 0x0c000000:external_irq=value&1;break;
                            case 0x02004000:mtimecmp=(mtimecmp&0xffffffff00000000ull)|value;break;
                            case 0x02004004:mtimecmp=(mtimecmp&0xffffffffull)|(uint64_t(value)<<32);break;
                            case 0x0200bff8:mtime=(mtime&0xffffffff00000000ull)|value;break;
                            case 0x0200bffc:mtime=(mtime&0xffffffffull)|(uint64_t(value)<<32);break;
                        }
                        dr.error=false;if(!dr.write)dr.data=old;
                    } else if(!dr.error) {
                        if(dr.write)for(unsigned byte=0;byte<4;++byte)
                            if(dr.mask&(1u<<byte))memory[dr.address-BASE+byte]=uint8_t(dr.data>>(byte*8));
                        if(!dr.write)dr.data=word(dr.address);
                    }
                    dr.delay=waits?random32(rng)%13:0;
                }
            }
            d.clk=1;d.eval();
            if(cycle==19999999){std::cerr<<output;std::fprintf(stderr,"TIMEOUT pc=%08x retired=%llu traps=%llu\n",d.trace_pc,(unsigned long long)retired,(unsigned long long)traps);throw std::runtime_error("architectural test timeout");}
        }
    }catch(const std::exception& e){std::cerr<<"ACT_FAIL "<<e.what()<<"\n";return 1;}
}
