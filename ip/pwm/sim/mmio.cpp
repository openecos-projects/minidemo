#include "Vrv32_peripherals.h"
#include "verilated.h"
#include "../../i2c/sim/i2c_bus.h"
#include <cstdio>
#include <random>
struct Bench {
    Vrv32_peripherals dut;
    I2cBus bus;
    std::mt19937 rng{7123};
    uint64_t now=0;
    unsigned requests=0,backpressure=0,aborts=0;
    void tick() {
        for(unsigned phase=0;phase<2;++phase){dut.clk=phase;dut.eval();bus.update(now,dut.i2c_scl_release,dut.i2c_sda_release,dut.reset);
            dut.gpio_i=(dut.gpio_o & dut.gpio_oe) | (0xa0 & ~dut.gpio_oe);dut.i2c_scl_i=bus.scl;dut.i2c_sda_i=bus.sda;dut.eval();now+=5000;}
    }
    void check(bool ok,const char*msg){if(!ok)throw std::runtime_error(msg);}
    void reset() {
        dut.gpio_i=0xa0;dut.reset=1;dut.req_valid=0;dut.rsp_ready=0;dut.uart_rx=1;dut.spi_miso=1;tick();tick();dut.reset=0;tick();
    }
    uint32_t access(uint32_t address,bool write,uint32_t data,unsigned mask=15,bool fetch=false,bool error=false) {
        check(dut.req_ready,"bus not idle");dut.req_valid=1;dut.req_addr=address;dut.req_write=write;dut.req_wdata=data;
        dut.req_wstrb=mask;dut.req_rmask=mask;dut.req_fetch=fetch;dut.rsp_ready=0;tick();++requests;dut.req_valid=0;
        unsigned wait=0;while(!dut.rsp_valid){tick();if(++wait>10)throw std::runtime_error("MMIO timeout");}
        check(bool(dut.rsp_error)==error,"MMIO response error mismatch");auto value=dut.rsp_rdata;
        // APB must have completed exactly once even while the response stalls.
        for(unsigned n=rng()%13;n;n--){dut.req_addr=rng();dut.req_wdata=rng();dut.req_write=rng()&1;tick();++backpressure;
            check(dut.rsp_valid && !dut.req_ready && dut.rsp_rdata==value && bool(dut.rsp_error)==error,"response changed under backpressure");}
        dut.rsp_ready=1;tick();dut.rsp_ready=0;return value;
    }
    void run() {
        reset();
        auto wr=[&](unsigned a,unsigned v){access(0x10004000+a,true,v);};
        auto rd=[&](unsigned a){return access(0x10004000+a,false,0);};
        for(unsigned n=0;n<3000;n++){
            unsigned div=rng()&0xffff,cmp=rng()&0xffff;wr(4,div);wr(12,cmp);
            check(rd(4)==div && rd(12)==cmp,"PWM register readback");
            unsigned offset=16+4*(n%4),value=rng()&0xffff;wr(offset,value);check(rd(offset)==value,"PWM channel readback");
            access(0x10004004,true,0,rng()%15,false,true);
            access(0x10004005,false,0,15,false,true);
            access(0x10004004,false,0,15,true,true);
            access(0x10004040,false,0,15,false,true);
            check(rd(4)==div,"invalid access modified PWM");
        }
        access(0x0c000014,true,5);access(0x0c002000,true,32);
        wr(0,4);wr(4,0);wr(12,10);wr(36,1);wr(0,3);
        for(unsigned n=0;n<30;n++)tick();check(dut.external_irq,"PWM external IRQ missing");
        check(access(0x0c200004,false,0)==5,"PWM claim ID");
        wr(0,0);check(rd(32)==1,"PWM IRQ status");access(0x0c200004,true,5);
        for(unsigned n=0;n<10;n++)tick();check(!dut.external_irq,"PWM IRQ did not clear");
        auto paused=rd(8);for(unsigned n=0;n<100;n++)tick();check(rd(8)==paused,"PWM pause did not retain count");
        access(0x10002020,true,0x1e);access(0x1000201c,true,0x1e);
        wr(0,4);wr(4,2);wr(12,40);wr(16,0);wr(20,40);wr(24,20);wr(28,10);wr(0,2);
        for(unsigned n=0;n<1000;n++){tick();check((dut.gpio_oe&0x1e)==0x1e,"PWM pinmux direction");check((dut.gpio_o&6)==2,"PWM endpoint duty");}
        std::printf("PWM_MMIO_PASS requests=%u response_stall_cycles=%u\n",requests,backpressure);

    }
};
int main(){try{Bench b;b.run();return 0;}catch(const std::exception&e){std::fprintf(stderr,"PWM_MMIO_FAIL %s\n",e.what());return 1;}}
