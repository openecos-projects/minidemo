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
    uint32_t read(unsigned offset){return access(0x10001000+offset,false,0);}
    void write(unsigned offset,unsigned value){access(0x10001000+offset,true,value);}
    void command(unsigned data,unsigned command) {
        write(8,data);write(16,command);uint32_t status;unsigned count=0;
        do{status=read(20);if(++count>50000)throw std::runtime_error("MMIO command timeout");}while(!(status&1) || (status&2));
        check(!(status&0xa0),"MMIO command error/NACK");check(dut.i2c_irq,"MMIO IRQ missing");write(16,1);tick();tick();check(!dut.i2c_irq,"MMIO IRQ sticky after ack");
    }
    void run() {
        reset();
        auto wr=[&](unsigned a,unsigned v){access(0x10002000+a,true,v);};
        auto rd=[&](unsigned a){return access(0x10002000+a,false,0);};
        unsigned values[9]={0};
        for(unsigned n=0;n<3000;n++){
            const unsigned ids[]={0,2,4,5,7,8};unsigned id=ids[rng()%6],v=rng();
            wr(id*4,v);values[id]=v&255;
            for(unsigned k:ids)check(rd(k*4)==values[k],"GPIO register scoreboard");
            access(0x10002000+id*4,true,0,rng()%15,false,true);
            access(0x10002001+id*4,false,0,15,false,true);
            access(0x10002000+id*4,false,0,15,true,true);
            access(0x10002040,false,0,15,false,true);
            check(rd(id*4)==values[id],"invalid access modified GPIO");
        }
        wr(0x1c,0);wr(0,15);wr(8,0);wr(0x28,5);
        check(rd(4)==0xa5,"GPIO pad readback");
        wr(0x2c,1);wr(0x30,3);check(rd(4)==0xa7,"GPIO atomic operations repeated");
        wr(8,0);wr(0x2c,1);wr(0x10,0);wr(0x14,1);wr(0x24,255);wr(0x0c,1);
        access(0x0c00000c,true,3);access(0x0c002000,true,8);
        wr(0x28,1);for(unsigned n=0;n<10;n++)tick();
        check(dut.external_irq,"GPIO external IRQ missing");
        check(access(0x0c200004,false,0)==3,"GPIO claim ID");
        check(rd(0x18)==1,"GPIO event missing");
        check(rd(0x24)==0,"GPIO read-clear repeated or missing");
        access(0x0c200004,true,3);for(unsigned n=0;n<10;n++)tick();
        check(!dut.external_irq,"GPIO IRQ sticky after complete");
        std::printf("GPIO_MMIO_PASS requests=%u response_stall_cycles=%u\n",requests,backpressure);

    }
};
int main(){try{Bench b;b.run();return 0;}catch(const std::exception&e){std::fprintf(stderr,"GPIO_MMIO_FAIL %s\n",e.what());return 1;}}
