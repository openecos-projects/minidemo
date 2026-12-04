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
            dut.i2c_scl_i=bus.scl;dut.i2c_sda_i=bus.sda;dut.eval();now+=5000;}
    }
    void check(bool ok,const char*msg){if(!ok)throw std::runtime_error(msg);}
    void reset() {
        dut.reset=1;dut.req_valid=0;dut.rsp_ready=0;dut.uart_rx=1;dut.spi_miso=1;tick();tick();dut.reset=0;tick();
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
        auto wr=[&](unsigned a,unsigned v){access(0x0c000000+a,true,v);};
        auto rd=[&](unsigned a){return access(0x0c000000+a,false,0);};
        for(unsigned n=0;n<5000;n++){
            unsigned id=1+rng()%31,value=rng();wr(id*4,value);
            check(rd(id*4)==(value&15),"PLIC priority decode");
            access(0x0c000001+id*4,true,0,15,false,true);
            access(0x0c000000+id*4,true,0,rng()%15,false,true);
            access(0x0c000000+id*4,false,0,15,true,true);
            access(0x0c001000,true,0,15,false,true);
            access(0x0c001004,false,0,15,false,true);
            check(rd(id*4)==(value&15),"invalid access modified priority");
        }
        wr(4,1);wr(0x2000,2);wr(0x200000,0);
        // Empty UART TX interrupt supplies a real level source to the PLIC.
        access(0x10000001,true,0x200,2);
        for(unsigned n=0;n<10;n++)tick();
        check(dut.external_irq,"registered external IRQ missing");
        check(rd(0x200004)==1,"UART claim ID");
        for(unsigned n=0;n<10;n++)tick();
        check(rd(0x200004)==0 && !dut.external_irq,"claim repeated during response stall");
        access(0x10000001,true,0,2);wr(0x200004,1);
        for(unsigned n=0;n<10;n++)tick();
        check(rd(0x200004)==0,"completed disabled source retriggered");
        std::printf("PLIC_MMIO_PASS requests=%u response_stall_cycles=%u\n",requests,backpressure);

    }
};
int main(){try{Bench b;b.run();return 0;}catch(const std::exception&e){std::fprintf(stderr,"PLIC_MMIO_FAIL %s\n",e.what());return 1;}}
