#include "Vrv32_csr.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <stdexcept>

static uint32_t random32(uint32_t& x){x^=x<<13;x^=x>>17;x^=x<<5;return x;}
int main(int argc,char** argv) {
    Verilated::commandArgs(argc,argv);
    Vrv32_csr d;
    uint64_t cycle=0,instret=0,steps=0;uint32_t inhibit=0,rng=0x25ed4971;
    d.irq_external=d.irq_timer=d.irq_software=d.trap_enter=d.return_enter=0;
    d.trap_pc=d.trap_cause=d.trap_value=0;d.access_write=0;
    auto tick=[&](bool reset,bool retired,bool write,uint32_t addr,uint32_t data) {
        d.clk=0;d.reset=reset;d.retired=retired;d.write_enable=write;d.write_addr=addr;d.write_data=data;d.eval();
        const uint64_t old_cycle=cycle,old_instret=instret;
        if(reset){cycle=instret=0;inhibit=0;}
        else {
            if(!(inhibit&1))++cycle;
            if(retired&&!(inhibit&4))++instret;
            if(write)switch(addr) {
                case 0xb00:cycle=(old_cycle&0xffffffff00000000ull)|data;break;
                case 0xb80:cycle=(old_cycle&0xffffffffull)|(uint64_t(data)<<32);break;
                case 0xb02:instret=(old_instret&0xffffffff00000000ull)|data;break;
                case 0xb82:instret=(old_instret&0xffffffffull)|(uint64_t(data)<<32);break;
                case 0x320:inhibit=data&5;break;
            }
        }
        d.clk=1;d.eval();++steps;
        for(uint32_t a:{0xb00,0xb80,0xb02,0xb82,0x320}) {
            d.read_addr=a;d.eval();
            uint32_t expected=a==0xb00?uint32_t(cycle):a==0xb80?uint32_t(cycle>>32):
                a==0xb02?uint32_t(instret):a==0xb82?uint32_t(instret>>32):inhibit;
            if(d.illegal||d.read_data!=expected) {
                std::fprintf(stderr,"CSR_FAIL step=%llu csr=%03x got=%08x expected=%08x\n",
                    (unsigned long long)steps,a,d.read_data,expected);throw std::runtime_error("counter mismatch");
            }
        }
    };
    tick(true,false,false,0,0);
    // Every carry length, including low-to-high overflow and full 64-bit wrap.
    for(unsigned bit=0;bit<=64;++bit)for(unsigned mode=0;mode<4;++mode) {
        uint64_t value=bit==64?~uint64_t(0):(uint64_t(1)<<bit)-1;
        tick(false,true,true,0x320,5);
        tick(false,true,true,0xb00,uint32_t(value));tick(false,true,true,0xb80,uint32_t(value>>32));
        tick(false,true,true,0xb02,uint32_t(value));tick(false,true,true,0xb82,uint32_t(value>>32));
        tick(false,true,true,0x320,(mode&1)|((mode&2)<<1));
        for(unsigned n=0;n<8;++n)tick(false,n!=3,false,0,0);
    }
    constexpr uint32_t addresses[]={0xb00,0xb80,0xb02,0xb82,0x320,0x340,0x323,0xb03};
    for(unsigned n=0;n<250000;++n) {
        uint32_t r=random32(rng);
        tick((r&0x1fff)==0,(r&1)!=0,(r&6)==0,addresses[(r>>3)&7],random32(rng));
    }
    for(unsigned group:{0x320,0xb00,0xb80})for(unsigned index=3;index<32;++index) {
        d.read_addr=group+index;d.access_write=1;d.eval();
        if(d.illegal||d.read_data!=0)throw std::runtime_error("machine HPM not RAZ/WI");
    }
    for(unsigned group:{0xc00,0xc80})for(unsigned index=0;index<32;++index) {
        d.read_addr=group+index;d.access_write=0;d.eval();
        if(!d.illegal)throw std::runtime_error("unadvertised user counter alias accepted");
    }
    // M-only harts do not expose the lower-mode counter enable CSR. Check both
    // pure reads and writes; returning zero without raising illegal is wrong.
    for(unsigned write:{0,1}) {
        d.read_addr=0x306;d.access_write=write;d.eval();
        if(!d.illegal)throw std::runtime_error("M-only mcounteren access accepted");
    }
    d.final();std::printf("CSR_PASS counter_cycles=%llu carry_boundaries=65 inhibit_modes=4\n",(unsigned long long)steps);
}
