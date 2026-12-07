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
    unsigned requests=0,backpressure=0,external_gpio=0xa0;
    void tick() {
        for(unsigned phase=0;phase<2;++phase){dut.clk=phase;dut.eval();bus.update(now,dut.i2c_scl_release,dut.i2c_sda_release,dut.reset);
            dut.gpio_i=(dut.gpio_o & dut.gpio_oe) | (external_gpio & ~dut.gpio_oe);dut.i2c_scl_i=bus.scl;dut.i2c_sda_i=bus.sda;dut.eval();now+=5000;}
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
        reset();dut.reset_cause=7;
        auto wr=[&](unsigned a,unsigned v){access(0x10005000+a,true,v);};
        auto rd=[&](unsigned a){return access(0x10005000+a,false,0);};
        auto cfg=[&](unsigned a,unsigned v){wr(20,0x5f3759df);wr(a,v);};
        for(unsigned n=0;n<1000;n++){
            unsigned div=rng()&0xfffff,cmp=rng();cfg(4,div);cfg(12,cmp);
            check(rd(4)==div && rd(12)==cmp,"WDG configuration");
            wr(4,0);check(rd(4)==div,"WDG key protection");
            access(0x10005004,true,0,rng()%15,false,true);
            access(0x10005005,false,0,15,false,true);
            access(0x10005004,false,0,15,true,true);
            access(0x10005040,false,0,15,false,true);
            access(0x10005008,true,0,15,false,true);
            check(rd(4)==div,"invalid access modified WDG");
        }
        check(access(0x10006000,false,0)==7,"reset cause read");
        check(access(0x10006008,false,0)==0x52535401,"reset ID");
        access(0x10006004,true,0,15,false,true);
        access(0x10006008,true,0,15,false,true);
        access(0x1000600c,false,0,15,false,true);
        cfg(4,0);cfg(12,128);cfg(0,5);
        for(unsigned n=0;n<200;n++)tick();check(dut.wdg_reset_req,"WDG timeout missing");
        cfg(0,0);check(rd(16)==1,"WDG pending status");tick();check(!dut.wdg_reset_req,"WDG status did not clear");
        access(0x1000201c,true,32);external_gpio&=~32u;
        cfg(12,3);cfg(0,7);for(unsigned n=0;n<10;n++)tick();
        for(unsigned edge=0;edge<3;edge++){
            external_gpio|=32;for(unsigned n=0;n<20;n++)tick();
            check(bool(dut.wdg_reset_req)==(edge==2),"WDG external edge count");
            external_gpio&=~32u;for(unsigned n=0;n<8;n++)tick();
        }
        cfg(0,0);(void)rd(16);
        // Requests are accepted once even if the response remains stalled.
        unsigned soft=0,clears=0;
        dut.req_valid=1;dut.req_addr=0x10006004;dut.req_write=1;dut.req_wdata=0x52535421;
        dut.req_wstrb=dut.req_rmask=15;dut.req_fetch=0;dut.rsp_ready=0;
        tick();dut.req_valid=0;
        for(unsigned n=0;n<30;n++){dut.eval();soft+=dut.software_reset_req;tick();}
        check(soft==1 && dut.rsp_valid,"software reset request duplicated");dut.rsp_ready=1;tick();dut.rsp_ready=0;
        dut.req_valid=1;dut.req_addr=0x10006000;dut.req_wdata=5;tick();dut.req_valid=0;
        for(unsigned n=0;n<30;n++){dut.eval();if(dut.reset_cause_clear){check(dut.reset_cause_clear==5,"cause mask");clears++;}tick();}
        check(clears==1,"cause clear duplicated");
        std::printf("WDG_MMIO_PASS requests=%u response_stall_cycles=%u soft_pulses=%u clear_pulses=%u\n",requests,backpressure,soft,clears);
    }
};
int main(){try{Bench b;b.run();return 0;}catch(const std::exception&e){std::fprintf(stderr,"WDG_MMIO_FAIL %s\n",e.what());return 1;}}
