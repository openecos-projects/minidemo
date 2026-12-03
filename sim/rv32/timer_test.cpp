#include "Vrv32_peripherals.h"
#include "verilated.h"
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <random>
#include <stdexcept>
#include <string>

struct Bench {
    Vrv32_peripherals dut;
    std::mt19937_64 rng{0x3db79a6211ULL};
    uint64_t time=0,compare=UINT64_MAX,cycles=0,requests=0,reads=0,writes=0,aborts=0;
    uint64_t carries=0;
    bool software=false,error=false,write=false;
    uint32_t result=0,address=0,data=0;
    enum Phase {IDLE,WAIT,RESPONSE} phase=IDLE;
    unsigned delay=0;
    void require(bool okay,const char* message) {
        if(!okay)throw std::runtime_error(std::string(message)+" cycle="+std::to_string(cycles));
    }
    void check() {
        require(dut.req_ready==(!dut.reset && phase==IDLE),"request readiness");
        require(dut.rsp_valid==(!dut.reset && phase==RESPONSE),"response validity");
        if(dut.rsp_valid) {
            require(dut.rsp_error==error,"response error");
            require(dut.rsp_rdata==result,"response data");
        }
        require(dut.timer_irq==(time>=compare),"timer interrupt");
        require(dut.software_irq==software,"software interrupt");
    }
    void tick() {
        dut.clk=0;dut.eval();check();
        uint64_t next=time+1;
        if(dut.reset) {
            if(phase!=IDLE)++aborts;
            next=0;compare=UINT64_MAX;software=false;phase=IDLE;error=false;result=0;
        } else {
            for(unsigned bit=1;bit<=64;++bit) {
                uint64_t mask=bit==64 ? UINT64_MAX : (uint64_t(1)<<bit)-1;
                if((time&mask)==mask)carries|=uint64_t(1)<<(bit-1);
            }
            if(phase==IDLE && dut.req_valid) {
                ++requests;address=dut.req_addr;data=dut.req_wdata;write=dut.req_write;
                unsigned mask=write ? dut.req_wstrb : dut.req_rmask;
                bool legal=address>=0x02000000 && address<=0x02000010 && (address%4)==0;
                legal=legal && !dut.req_fetch && mask==15;
                error=!legal;
                if(legal){phase=WAIT;delay=2;}
                else {phase=RESPONSE;result=0;}
            } else if(phase==WAIT) {
                if(--delay==0) {
                    if(write)++writes;else ++reads;
                    switch(address-0x02000000) {
                        case 0: result=uint32_t(time);if(write)next=(next&0xffffffff00000000ULL)|data;break;
                        case 4: result=uint32_t(time>>32);if(write)next=(next&0xffffffffULL)|(uint64_t(data)<<32);break;
                        case 8: result=uint32_t(compare);if(write)compare=(compare&0xffffffff00000000ULL)|data;break;
                        case 12: result=uint32_t(compare>>32);if(write)compare=(compare&0xffffffffULL)|(uint64_t(data)<<32);break;
                        case 16: result=software;if(write)software=data&1;break;
                        default:require(false,"model address");
                    }
                    phase=RESPONSE;
                }
            } else if(phase==RESPONSE && dut.rsp_ready)phase=IDLE;
        }
        time=next;dut.clk=1;dut.eval();++cycles;check();
    }
    void transaction(unsigned offset,bool writing,uint32_t value=0) {
        dut.reset=0;dut.req_valid=0;
        while(phase!=IDLE){dut.rsp_ready=(rng()%3)!=0;tick();}
        dut.req_valid=1;dut.req_addr=0x02000000+offset;dut.req_write=writing;
        dut.req_wdata=value;dut.req_wstrb=15;dut.req_rmask=15;dut.req_fetch=0;
        tick();dut.req_valid=0;
        while(phase!=IDLE){dut.rsp_ready=(rng()%3)!=0;tick();}
    }
    void run() {
        dut.reset=1;dut.i2c_scl_i=1;dut.i2c_sda_i=1;dut.uart_rx=1;dut.spi_miso=0;dut.req_valid=0;dut.rsp_ready=0;
        // The first edge initializes synchronous state before observing IRQs.
        dut.clk=0;dut.eval();dut.clk=1;dut.eval();++cycles;
        tick();dut.reset=0;
        for(unsigned bit=1;bit<=64;++bit) {
            uint64_t target=bit==64 ? UINT64_MAX : (uint64_t(1)<<bit)-1;
            transaction(8,true,uint32_t(target));transaction(12,true,uint32_t(target>>32));
            transaction(0,true,0);transaction(4,true,uint32_t(target>>32));
            transaction(0,true,uint32_t(target));
            for(unsigned offset=0;offset<=16;offset+=4)transaction(offset,false);
        }
        require(carries==UINT64_MAX,"not all 64 carry boundaries reached");
        for(unsigned i=0;i<250000;++i) {
            dut.reset=(rng()%257)==0;dut.req_valid=(rng()%4)!=0;dut.rsp_ready=(rng()%3)!=0;
            dut.req_addr=(rng()%16)==0 ? 0x40000000 : 0x02000000+uint32_t(rng()%7)*4;
            if((rng()%32)==0)dut.req_addr|=1;
            dut.req_write=rng()&1;dut.req_fetch=(rng()%16)==0;dut.req_wdata=uint32_t(rng());
            dut.req_wstrb=(rng()%8)==0 ? unsigned(rng()&15) : 15;
            dut.req_rmask=(rng()%8)==0 ? unsigned(rng()&15) : 15;
            tick();
        }
        dut.reset=0;
        for(unsigned offset=0;offset<=16;offset+=4)transaction(offset,false);
        require(aborts>100 && writes>1000 && reads>1000,"insufficient transactions");
        std::cout<<"TIMER_BUS_PASS cycles="<<cycles<<" requests="<<requests<<" reads="<<reads
                 <<" writes="<<writes<<" reset_aborts="<<aborts<<" carry_boundaries=64\n";
    }
};
int main(int argc,char** argv) {
    Verilated::commandArgs(argc,argv);
    try {Bench bench;bench.run();return 0;}
    catch(const std::exception& e){std::cerr<<"TIMER_BUS_FAIL "<<e.what()<<"\n";return 1;}
}
