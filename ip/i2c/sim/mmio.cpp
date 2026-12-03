#include "Vrv32_peripherals.h"
#include "verilated.h"
#include "i2c_bus.h"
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
        reset();check(read(0)==0 && read(4)==65535,"MMIO reset mismatch");
        uint32_t prescale=65535,control=0,tx=0;
        for(unsigned i=0;i<3000;++i){unsigned which=rng()%3;uint32_t value=rng();
            if(which==0){control=value&63;write(0,control);}
            if(which==1){prescale=value&65535;write(4,value);}
            if(which==2){tx=value&255;write(8,value);}
            check(read(0)==control && read(4)==prescale && read(8)==tx,"MMIO register scoreboard");
            unsigned mask=rng()%15;access(0x10001004,true,0,mask,false,true);
            access(0x10001000+(rng()%16)*4,false,0,15,true,true);
            access(0x10001001+(rng()%16)*4,true,0,15,false,true);
            access(0x10001040,false,0,15,false,true);
        }
        write(4,24);write(0,0xc0);for(unsigned n=0;n<500;++n)tick();
        command(0xa0,0x90);command(0x52,0x10);command(0xc7,0x50);
        check(bus.memory[0x52]==0xc7 && bus.received.size()==3,"MMIO transaction repeated or data lost");
        for(unsigned offset=0;offset<64;++offset){reset();write(4,15);write(0,0x80);write(8,0xa0);write(16,0x90);
            for(unsigned n=0;n<offset*7;++n)tick();reset();++aborts;check(dut.i2c_scl_release && dut.i2c_sda_release,"reset left line driven");}
        std::printf("I2C_MMIO_PASS requests=%u response_stall_cycles=%u reset_offsets=%u\n",requests,backpressure,aborts);
    }
};
int main(){try{Bench b;b.run();return 0;}catch(const std::exception&e){std::fprintf(stderr,"I2C_MMIO_FAIL %s\n",e.what());return 1;}}
