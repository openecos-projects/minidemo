#include "Vfabric_test.h"
#include "verilated.h"
#include "reset_flash.h"
#include "../../ip/i2c/sim/i2c_bus.h"
#include <array>
#include <cstdio>
#include <deque>
#include <fstream>
#include <vector>
#include <iterator>
#include <random>
#include <stdexcept>

static void require(bool condition,const char* message){if(!condition)throw std::runtime_error(message);}
struct Expected {uint32_t data;bool error,check;};
struct Request {uint32_t address,data;unsigned mask;bool write,check,error;uint32_t expected;};
struct SingleThreadContext : VerilatedContext {SingleThreadContext(){threads(1);}};
struct Bench {
    SingleThreadContext context;Vfabric_test dut{&context};SpiFlash flash;I2cBus i2c;
    std::array<uint32_t,16384> memory{};
    std::array<uint32_t,1024> rom{};
    std::deque<Expected> response[2];Request request[2]{};bool valid[2]{};
    bool ready[2]{true,true};uint32_t result[2]{};
    uint64_t cycles=0,accepted[2]{},completed[2]{},blocked=0,simultaneous=0,resets=0;
    bool previous_reset=false;
    Bench(const char* image,const char* rom_image):flash(image){
        rom.fill(0x13);std::ifstream file(rom_image,std::ios::binary);require(bool(file),"ROM image missing");
        std::vector<unsigned char> raw{std::istreambuf_iterator<char>(file),{}};
        require(raw.size()<=4096&&raw.size()%4==0,"ROM reference size invalid");
        for(unsigned n=0;n<raw.size();n+=4)rom[n/4]=uint32_t(raw[n])|(uint32_t(raw[n+1])<<8)|(uint32_t(raw[n+2])<<16)|(uint32_t(raw[n+3])<<24);
        dut.clk=0;dut.reset=0;dut.uart_rx=1;dut.spi_miso=1;
        dut.i2c_scl_i=dut.i2c_sda_i=1;dut.gpio_i=0;dut.eval();
        dut.reset=1;dut.eval();for(int n=0;n<20;n++)step();
        dut.reset=0;for(int n=0;n<20;n++)step();
    }
    void io(){
        flash.reset_abort=dut.system_reset;
        dut.spi_miso=flash.update(dut.spi_cs_n,dut.spi_sck,dut.spi_mosi,context.time(),7000,108);
        // An on-chip warm reset never resets the external target.
        i2c.update(context.time(),dut.i2c_scl_release,dut.i2c_sda_release,false);
        dut.i2c_scl_i=i2c.scl;dut.i2c_sda_i=i2c.sda;dut.eval();
    }
    void step(){
        dut.i_req_valid=valid[0];dut.i_req_addr=request[0].address;dut.i_rsp_ready=ready[0];
        dut.d_req_valid=valid[1];dut.d_req_addr=request[1].address;dut.d_req_wdata=request[1].data;
        dut.d_req_write=request[1].write;dut.d_req_wstrb=request[1].mask;
        dut.d_req_rmask=request[1].mask;dut.d_rsp_ready=ready[1];
        dut.clk=0;dut.eval();io();
        bool fire[2]={bool(valid[0]&&dut.i_req_ready),bool(valid[1]&&dut.d_req_ready)};
        bool rv[2]={bool(dut.i_rsp_valid),bool(dut.d_rsp_valid)};
        uint32_t data[2]={dut.i_rsp_data,dut.d_rsp_data};bool error[2]={bool(dut.i_rsp_error),bool(dut.d_rsp_error)};
        if(!dut.system_reset){
            simultaneous+=valid[0]&&valid[1];
            for(int p=0;p<2;p++){
                if(rv[p]){
                    require(!response[p].empty(),"unowned or duplicated response");
                    Expected e=response[p].front();
                    require(e.error==error[p],"response error mismatch");
                    require(!e.check||e.data==data[p],"response data mismatch under arbitration/backpressure");
                    if(ready[p]){response[p].pop_front();result[p]=data[p];++completed[p];}else ++blocked;
                }
                if(fire[p]){
                    Request r=request[p];Expected e{r.expected,r.error,r.check};
                    if(r.address>=0x80000000u&&r.address<0x80010000u){
                        e.error=r.address&3;e.check=true;e.data=0;
                        unsigned index=(r.address-0x80000000u)/4;
                        if(!e.error){
                            if(r.write){for(unsigned b=0;b<4;b++)if(r.mask&(1u<<b))memory[index]=(memory[index]&~(255u<<(8*b)))|(r.data&(255u<<(8*b)));}
                            else e.data=memory[index];
                        }
                    }
                    if(r.address>=0x10000&&r.address<0x11000){
                        e.error=(r.address&3)||r.write;e.check=true;e.data=e.error?0:rom[(r.address-0x10000)/4];
                    }
                    response[p].push_back(e);++accepted[p];
                }
            }
        }
        context.timeInc(5000);dut.clk=1;dut.eval();io();context.timeInc(5000);
        for(int p=0;p<2;p++)if(fire[p])valid[p]=false;
        if(dut.system_reset){
            if(!previous_reset)++resets;
            for(int p=0;p<2;p++){valid[p]=false;response[p].clear();}
        }
        previous_reset=dut.system_reset;++cycles;
        require(cycles<4000000,"simulation timeout");
    }
    void start(int port,uint32_t address,bool write=false,uint32_t value=0,unsigned mask=15,bool check=false,uint32_t expected=0,bool error=false){
        require(!valid[port]&&response[port].empty(),"driver exceeded one outstanding request");
        request[port]={address,value,mask,write,check,error,expected};valid[port]=true;
    }
    void drain(){unsigned limit=10000;while((valid[0]||valid[1]||!response[0].empty()||!response[1].empty())&&--limit)step();require(limit,"transaction timeout");}
    uint32_t access(uint32_t address,bool write=false,uint32_t value=0,unsigned mask=15){start(1,address,write,value,mask);drain();return result[1];}
    void wait(unsigned n){while(n--)step();}
    void warm(){
        uint64_t before=resets;start(1,0x10006004,true,0x52535421);unsigned limit=1000;
        while(resets==before&&--limit)step();require(limit,"software reset missing");
        unsigned length=0;while(dut.system_reset){step();++length;}require(length>=16,"warm reset too short");
        wait(4);require(!dut.i_rsp_valid&&!dut.d_rsp_valid,"stale response after reset");
        require(dut.uart_tx&&dut.i2c_scl_release&&dut.i2c_sda_release,"pins not released by reset");
        require(dut.reset_cause&4,"software reset cause missing");
    }
    void i2c_setup(){access(0x10001004,true,3);access(0x10001000,true,0x80);}
    void i2c_send(unsigned value,unsigned flags){
        access(0x10001008,true,value);access(0x10001010,true,0x10|flags);
        unsigned limit=1000;uint32_t status;
        do{status=access(0x10001014);}while((status&2)&&--limit);
        require(limit&&!(status&0xa0),"I2C transfer did not receive ACK");
    }
    void wdg(unsigned offset,uint32_t value){access(0x10005014,true,0x5f3759df);access(0x10005000+offset,true,value);}
};
int main(int argc,char**argv){
    try{
        require(argc==4,"expected Flash image, seed and ROM binary");
        Bench b(argv[1],argv[3]);std::mt19937 random(std::stoul(argv[2]));
        for(unsigned n=0;n<16384;n++)b.access(0x80000000u+4*n,true,random());
        for(unsigned n=0;n<6000;n++){
            unsigned mode=n%10;
            uint32_t ia=0x80000000u+4*(random()%16384),da=0x80000000u+4*(random()%16384);
            if(mode==0)da=ia;
            if(mode==1)da=ia^0x8000;
            if(mode==2)ia|=1;
            if(mode==3)da|=2;
            if(mode==4)ia=0x10000000; // Fetching peripheral registers must fault.
            if(mode==8){ia=0x10000+4*(random()%1024);da=ia;}
            if(mode==9){ia=0x10000+4*(random()%1024);if(random()&1)ia|=1;}
            b.start(0,ia,false,0,15,mode==4,0,mode==4);
            b.start(1,da,random()&1,random(),1+(random()%15));
            unsigned limit=200;
            while((b.valid[0]||b.valid[1]||!b.response[0].empty()||!b.response[1].empty())&&--limit){
                b.ready[0]=(random()%4)==0;b.ready[1]=(random()%4)==0;b.step();
            }
            require(limit,"arbitration progress failure");
        }
        b.ready[0]=b.ready[1]=true;
        b.start(0,0x10000);b.ready[0]=false;b.wait(5);
        require(b.dut.i_rsp_valid,"missing held ROM response");b.warm();b.ready[0]=true;
        // Reset with an instruction response held and a completed byte-masked SRAM write.
        b.access(0x80001234,true,0xa5c3f00d,5);b.start(0,0x80001234);b.ready[0]=false;b.wait(5);
        require(b.dut.i_rsp_valid,"missing held SRAM response");b.warm();b.ready[0]=true;
        b.access(0x80001234); // The scoreboard retains accepted writes across reset.
        require(b.access(0x10006008)==0x52535401,"reset manager ID mismatch");
        // Reset a transmitted and partially received UART byte.
        b.access(0x10000000,true,0x80000000,8);b.access(0x10000000,true,1,1);
        b.access(0x10000000,true,0,2);b.access(0x10000000,true,0x03000000,8);
        b.access(0x10000000,true,0x55,1);b.dut.uart_rx=0;b.wait(6);
        require(!b.dut.uart_tx,"UART transfer did not start");b.dut.uart_rx=1;b.warm();
        // Claim an interrupt, leave it in service, and reset the complete interrupt path.
        b.access(0x0c00000c,true,3);b.access(0x0c002000,true,8);b.access(0x0c200000,true,0);
        b.access(0x1000200c,true,1);b.dut.gpio_i=1;b.wait(10);
        require(b.dut.external_irq,"GPIO/PLIC notification missing");
        require(b.access(0x0c200004)==3,"PLIC claim mismatch");
        b.dut.gpio_i=0;b.warm();require(b.access(0x0c200004)==0,"PLIC servicing survived reset");
        // External I2C state survives reset; the chip must release its open-drain outputs.
        b.i2c.memory[19]=0x69;b.i2c.external_sda_low=true;b.wait(3);b.warm();
        require(!b.dut.i2c_sda_i&&b.i2c.memory[19]==0x69,"external target was incorrectly reset");
        b.i2c.external_sda_low=false;b.wait(6);
        // Interrupt a real target write, then recover using STOP and a new transaction.
        b.i2c_setup();b.i2c_send(0xa0,0x80);b.i2c_send(0x33,0);
        b.access(0x10001008,true,0x57);b.access(0x10001010,true,0x10);
        unsigned limit_i2c=1000;
        while(!(b.i2c.state==I2cBus::Receive&&b.i2c.bits==3)&&--limit_i2c)b.step();
        require(limit_i2c,"missing I2C in-flight coverage");b.warm();
        require(b.i2c.memory[0x33]==0,"partial I2C byte committed to target");
        b.i2c_setup();b.access(0x10001010,true,0x40);b.wait(200);
        b.i2c_send(0xa0,0x80);b.i2c_send(0x33,0);b.i2c_send(0x96,0x40);
        require(b.i2c.memory[0x33]==0x96,"I2C target recovery failed");
        // WDG resets during Flash opcode, address and data. All timing checks remain enabled.
        for(unsigned delay: {16u,48u,100u}){
            b.wdg(4,0);b.wdg(12,delay);b.wdg(0,5);
            unsigned previous=b.flash.aborts;uint64_t before=b.resets;
            b.start(0,0x30000100);unsigned limit=500;
            while(b.resets==before&&--limit)b.step();require(limit,"watchdog reset missing");
            while(b.dut.system_reset)b.step();b.wait(4);
            require(b.dut.reset_cause&2,"watchdog cause missing");
            require(b.flash.aborts==previous+1,"missing in-flight Flash abort");
            uint32_t expected=0;for(unsigned k=0;k<4;k++)expected|=uint32_t(((0x100+k)*29+11)&255)<<(8*k);
            b.start(0,0x30000100,false,0,15,true,expected);b.drain();
        }
        require(b.blocked>1000&&b.simultaneous>1000,"insufficient contention/backpressure coverage");
        std::printf("FABRIC_PASS seed=%s cycles=%llu I=%llu D=%llu held=%llu concurrent=%llu resets=%llu flash_aborts=%u\n",argv[2],(unsigned long long)b.cycles,(unsigned long long)b.accepted[0],(unsigned long long)b.accepted[1],(unsigned long long)b.blocked,(unsigned long long)b.simultaneous,(unsigned long long)b.resets,b.flash.aborts);
        return 0;
    }catch(const std::exception& e){std::fprintf(stderr,"FABRIC_FAIL %s\n",e.what());return 1;}
}
