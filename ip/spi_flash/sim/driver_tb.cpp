#include <verilated.h>
#include "Vspi_flash_ip.h"
#include <array>
#include <vector>
#include <cstdio>
#include <cstdlib>
#include <algorithm>
extern "C" {
#include "../sw/spi_flash_ip.h"
}
static Vspi_flash_ip dut;
static std::vector<uint8_t> memory(1<<24,255);
static bool prev_cs=true,prev_sck=false,wel=false;
static unsigned busy_reads=0,bit_count=0,wire_byte=0,op=0,address=0;
static unsigned commands=0,programs=0,erases=0,apbs=0;
static std::vector<uint8_t> frame;
static void require(bool good,const char *msg){if(!good){std::fprintf(stderr,"DRIVER_FAIL %s\n",msg);std::exit(1);}}
static uint8_t response(unsigned byte){
    if(op==0x9f){const uint8_t id[]={0x20,0xba,0x18};return byte>=1&&byte<=3?id[byte-1]:255;}
    if(op==5)return uint8_t((wel?2:0)|(busy_reads?1:0));
    if(op==3 && byte>=4)return memory[(address+byte-4)&0xffffff];
    if(op==11 && byte>=5)return memory[(address+byte-5)&0xffffff];
    return 255;
}
static void pins(){
    bool cs=dut.spi_cs_n&1,sck=dut.spi_sck;
    if(prev_cs&&!cs){bit_count=wire_byte=op=address=0;frame.clear();commands++;}
    if(!cs&&!prev_sck&&sck){
        wire_byte=(wire_byte<<1)|dut.spi_mosi;bit_count++;
        if(bit_count%8==0){
            frame.push_back(uint8_t(wire_byte));wire_byte=0;
            if(frame.size()==1)op=frame[0];
            if(frame.size()>=2&&frame.size()<=4)address=(address<<8)|frame.back();
        }
    }
    if(!cs&&prev_sck&&!sck)dut.spi_miso=(response(bit_count/8)>>(7-bit_count%8))&1;
    if(!prev_cs&&cs){
        require(bit_count%8==0,"fractional byte");
        if(op==6)wel=true;
        if(op==4)wel=false;
        if(op==5&&busy_reads)busy_reads--;
        if(op==2){
            require(wel&&frame.size()>4,"PP without WREN/data");
            for(unsigned i=4;i<frame.size();i++)memory[(address&0xffff00)|((address+i-4)&255)]&=frame[i];
            wel=false;busy_reads=2;programs++;
        }
        if(op==0x20){require(wel&&frame.size()==4,"erase frame");
            std::fill(memory.begin()+(address&0xfff000),memory.begin()+((address&0xfff000)+4096),255);
            wel=false;busy_reads=2;erases++;
        }
    }
    prev_cs=cs;prev_sck=sck;
}
static void cycle(){dut.pclk=0;dut.eval();pins();dut.eval();dut.pclk=1;dut.eval();pins();dut.eval();}
static uint32_t access(uint32_t a,bool w,uint32_t v){
    dut.paddr=a;dut.pwrite=w;dut.pwdata=v;dut.pstrb=w?15:0;dut.psel=1;dut.penable=0;cycle();
    dut.penable=1;
    uint32_t out=0;bool done=false;
    for(unsigned n=0;n<1000000;n++){
        dut.pclk=0;dut.eval();pins();dut.eval();
        if(dut.pready){if(dut.pslverr)std::fprintf(stderr,"APB_ERROR addr=%08x write=%d data=%08x\n",a,w,v);require(!dut.pslverr,"unexpected APB error");out=dut.prdata;done=true;}
        dut.pclk=1;dut.eval();pins();dut.eval();if(done)break;
    }
    require(done,"bus timeout");dut.psel=0;dut.penable=0;cycle();apbs++;return out;
}
extern "C" uint32_t host_read(uintptr_t a){return access(uint32_t(a),false,0);}
extern "C" void host_write(uintptr_t a,uint32_t v){(void)access(uint32_t(a),true,v);}
int main(int argc,char**argv){
    Verilated::commandArgs(argc,argv);dut.spi_miso=1;dut.presetn=0;
    for(int i=0;i<30;i++)cycle();dut.presetn=1;for(int i=0;i<30;i++)cycle();
    sf_ip s{};require(sf_init(&s,0x10000000,100000)==0,"init");
    require(sf_configure(&s,0,1,8,0,0x0b,3,8,1)==0,"configure");
    uint8_t id[3];require(sf_read_id(&s,id)==0,"read ID");
    require(id[0]==0x20&&id[1]==0xba&&id[2]==0x18,"ID bytes");
    std::array<uint8_t,600> input{},output{};
    for(unsigned i=0;i<input.size();i++)input[i]=uint8_t(i*17+(i>>2));
    require(sf_program(&s,&sf_n25q128,0x1f3,input.data(),input.size())==0,"program across pages");
    require(programs==4,"page boundaries");
    require(sf_read(&s,&sf_n25q128,0x1f3,output.data(),output.size())==0,"long read");
    require(input==output,"driver byte order");
    require(memory[0x1f2]==255&&memory[0x1f3+input.size()]==255,"adjacent bytes");
    for(unsigned a=0x1f0;a<0x44c;a+=4){
        uint32_t want=0;for(unsigned b=0;b<4;b++)want|=uint32_t(memory[a+b])<<(8*b);
        require(access(0x30000000+a,false,0)==want,"mapped after program");
    }
    require(sf_erase(&s,&sf_n25q128,0)==0&&erases==1,"erase");
    require(sf_read(&s,&sf_n25q128,0x1f3,output.data(),output.size())==0,"read erased");
    require(std::all_of(output.begin(),output.end(),[](uint8_t b){return b==255;}),"erased content");
    unsigned before=commands;
    require(sf_erase(&s,&sf_n25q128,1)==SF_ARGUMENT,"unaligned erase rejection");
    require(sf_program(&s,&sf_n25q128,0xffffff,input.data(),2)==SF_ARGUMENT,"overflow rejection");
    require(commands==before,"invalid call no SPI side effects");
    uint8_t op85=0x85;
    require(sf_transfer(&s,&op85,nullptr,1,1)==0,"held command");
    require((dut.spi_cs_n&1)==0,"hold CS");require(sf_release(&s)==0&&(dut.spi_cs_n&1),"release");
    std::printf("DRIVER_PASS apb=%u commands=%u programs=%u erases=%u bytes=600\n",apbs,commands,programs,erases);
}
