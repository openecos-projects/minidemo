#include "Vecos_bootrom.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <random>
#include <stdexcept>
#include <vector>
struct Ref{bool valid=false,error=false;uint32_t value=0;unsigned due=0;};
int main(int argc,char**argv){try{
    if(argc!=3)throw std::runtime_error("image argument missing");
    std::ifstream file(argv[1],std::ios::binary);std::vector<uint8_t> bytes((std::istreambuf_iterator<char>(file)),{});
    if(bytes.empty())throw std::runtime_error("empty image");
    std::vector<uint32_t> words(1024,0x13);for(unsigned i=0;i<bytes.size();i++)words[i/4]=(words[i/4]&~(255u<<((i%4)*8)))|(uint32_t(bytes[i])<<((i%4)*8));
    VerilatedContext context;context.threads(1);Vecos_bootrom d{&context};std::mt19937 random(431);unsigned latency=std::stoul(argv[2]);
    Ref ref;bool request=false;unsigned sent=0,received=0,held=0,resets=0,errors=0,sequence=0;
    d.clk=0;d.reset=1;d.req_valid=0;d.rsp_ready=0;d.req_addr=0;d.req_write=0;d.eval();
    for(unsigned cycle=0;cycle<100000;cycle++){
        bool reset=cycle<3||(received>=3072&&random()%251==0);d.reset=reset;d.clk=0;
        if(reset){request=false;ref.valid=false;++resets;}
        else if(!request && (sequence<3072||random()%3)){
            request=true;
            if(sequence<3072){d.req_addr=0x10000+4*(sequence/3);d.req_write=sequence%3==1;++sequence;}
            else{d.req_addr=(random()%4==0 ? 0xf000 : 0x10000)+(random()%0x2000);d.req_write=random()%4==0;}
        }
        d.req_valid=request;d.rsp_ready=random()%4==0;d.eval();
        if(!reset){
            if(bool(d.rsp_valid)!=(ref.valid&&cycle>=ref.due))throw std::runtime_error("response validity/latency mismatch");
            if(d.rsp_valid){
                if(bool(d.rsp_error)!=ref.error||d.rsp_rdata!=ref.value)throw std::runtime_error("ROM data/error mismatch");
                if(d.rsp_ready){ref.valid=false;++received;}else ++held;
            }
            if(request&&d.req_ready){
                if(ref.valid)throw std::runtime_error("accepted more than one request");
                ref.valid=true;ref.due=cycle+latency;
                ref.error=d.req_write||d.req_addr<0x10000||d.req_addr>=0x11000||(d.req_addr&3);
                ref.value=ref.error?0:words[(d.req_addr-0x10000)/4];errors+=ref.error;request=false;++sent;
            }
        }
        d.clk=1;d.eval();context.timeInc(10);
    }
    if(sequence!=3072||held<1000||received<10000||errors<1000||resets<100)throw std::runtime_error("coverage missing");
    std::printf("BOOTROM_UNIT_PASS requests=%u responses=%u errors=%u held=%u resets=%u\n",sent,received,errors,held,resets);return 0;
}catch(const std::exception&e){std::fprintf(stderr,"BOOTROM_UNIT_FAIL %s\n",e.what());return 1;}}
