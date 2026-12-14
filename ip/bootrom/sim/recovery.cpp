#include "Vrv32_soc.h"
#include "verilated.h"
#include "../../../sim/spi_flash_model.h"
#include <cstdio>
#include <string>
#include <vector>
#include <fstream>
#include <iterator>
#include <stdexcept>
static void check(bool value,const char* message){if(!value)throw std::runtime_error(message);}
static std::vector<uint8_t> bytes(const char* path){std::ifstream f(path,std::ios::binary);check(bool(f),"packet open failure");return {(std::istreambuf_iterator<char>(f)),{}};}
int main(int argc,char**argv){try{
    check(argc==6,"expected flash, first packet, good packet, scenario, expected errors");
    const std::string scenario=argv[4];unsigned expected_errors=std::stoul(argv[5]);
    const bool contiguous=scenario=="framing_full" || scenario=="framing_full_shift";
    const bool idle_gap=scenario=="framing_gap_shift";
    const bool delayed_tail=scenario=="queued_delayed_tail";
    const uint64_t gap=delayed_tail ? 4800000 : 0;
    const unsigned host_bit=contiguous ? 868 : 864;
    const unsigned frame_bits=contiguous ? 10 : 11;
    const unsigned shift=scenario=="framing_full_shift" ? 378 : idle_gap ? 216 : 0;
    const bool framing=contiguous || idle_gap;
    const int framing_index=framing ? 0 : scenario=="framing" ? 5 :
        scenario.rfind("framing_magic_",0)==0 ? std::stoi(scenario.substr(14)) : -1;
    // Characterize the GPIO read boundary on this internal SoC and ROM.
    const bool pulse=scenario=="strap_43" || scenario=="strap_44";
    const unsigned high_cycles=scenario=="strap_43" ? 43 : 44;
    const bool expect_flash=scenario=="valid_flash" || scenario=="strap_43";
    auto first=bytes(argv[2]),good=bytes(argv[3]);
    VerilatedContext context;context.threads(1);context.randReset(2);context.randSeed(537);Vrv32_soc d{&context};SpiFlash flash(argv[1]);
    d.clk=0;d.reset=0;d.uart_rx=d.spi_miso=d.i2c_scl_i=d.i2c_sda_i=1;d.gpio_i=scenario=="strap" || pulse;d.eval();d.reset=1;d.eval();
    std::string output;int stage=-1;unsigned wait=0;uint8_t byte=0;
    unsigned ready_count=0,error_count=0,sends=0;uint64_t send_start=0,packet_end=0,rejected=0;bool sending=false;
    const std::vector<uint8_t>* packet=nullptr;uint64_t first_uart=0;
    for(uint64_t cycle=0;cycle<60000000;cycle++){
        d.reset=cycle<12;
        if(pulse)d.gpio_i=cycle<12+high_cycles;
        if(send_start&&cycle>=send_start&&sending){
            uint64_t elapsed=cycle-send_start;
            // Pause just below the packet timeout after the rejected header.
            const uint64_t header_end=32*host_bit*frame_bits;
            bool paused=sends==1 && elapsed>=header_end && elapsed<header_end+gap;
            if(sends==1 && elapsed>=header_end+gap)elapsed-=gap;
            uint64_t bit=elapsed/host_bit,index=bit/frame_bits,part=bit%frame_bits;
            if(paused)d.uart_rx=1;
            else if(index<packet->size()){
                d.uart_rx=part==0?0:part<=8?(((*packet)[index]>>(part-1))&1):1;
                // Preserve every data bit. For back-to-back 8N1, raise RX again
                // after the bad stop sample so the next start can be detected.
                if(sends==1 && int(index)==framing_index && part>=9 &&
                   (!framing || (part==9 && (!contiguous || (cycle-send_start)%host_bit<700))))
                    d.uart_rx=0;
            }else{sending=false;d.uart_rx=1;packet_end=cycle;}
        }
        for(unsigned phase=0;phase<2;phase++){
            d.clk=phase;d.spi_miso=cycle<8 ? 1 : flash.update(d.spi_cs_n,d.spi_sck,d.spi_mosi,context.time(),7000,108);d.eval();
            d.spi_miso=cycle<8 ? 1 : flash.update(d.spi_cs_n,d.spi_sck,d.spi_mosi,context.time(),7000,108);d.eval();
#ifdef ECOS_TIMED_SRAM
            const uint64_t next_edge=context.time()+5000;
            while(d.eventsPending()&&d.nextTimeSlot()<next_edge){
                context.time(d.nextTimeSlot());
                d.spi_miso=cycle<8?1:flash.update(d.spi_cs_n,d.spi_sck,d.spi_mosi,context.time(),7000,108);d.eval();
                d.spi_miso=cycle<8?1:flash.update(d.spi_cs_n,d.spi_sck,d.spi_mosi,context.time(),7000,108);d.eval();
            }
            context.time(next_edge);
#else
            context.timeInc(5000);
#endif
        }
        if(cycle==8)check(d.spi_cs_n&&!d.spi_sck,"Flash pins did not settle under cold reset");
        if(scenario=="idle_timeout"&&ready_count>1)throw std::runtime_error("idle wait triggered retry");
        if(d.reset)continue;check(!d.fault,"CPU exception during ROM recovery");
        if(stage<0){if(!d.uart_tx){stage=0;wait=432;byte=0;if(!first_uart)first_uart=cycle;}continue;}
        if(--wait)continue;
        check(stage!=0||!d.uart_tx,"bad UART start bit");
        if(stage>=1&&stage<=8)byte|=uint8_t(d.uart_tx)<<(stage-1);
        if(stage==9){
            check(d.uart_tx,"bad UART stop bit");output+=char(byte);std::putchar(byte);stage=-1;
            if(output.size()>=6&&output.substr(output.size()-6)=="READY\n"){
                ++ready_count;
                check(!sending,"READY before host finished queued packet");
                check(ready_count<=expected_errors+1 && ready_count==error_count+1,"unexpected recovery attempt");
                if(ready_count>1){
                    check(packet_end && rejected,"retry before rejection");
                    const auto last=packet_end>rejected ? packet_end : rejected;
                    check(cycle>=last+5000000 && cycle<last+5200000,"retry outside quiet-time budget");
                }
                packet=ready_count==1?&first:&good;
                send_start=cycle+2000+shift+(ready_count==1&&scenario=="idle_timeout"?6000000:0);sending=true;++sends;
            }
            if(output.size()>=4&&output.substr(output.size()-4)=="ERR\n"){
                rejected=cycle;
                check(++error_count<=expected_errors && error_count==ready_count,"unexpected rejection");
                if(framing)check(sending && cycle<send_start+100000,"late framing rejection");
                if(scenario.rfind("truncated_",0)==0)
                    check(packet_end && cycle>packet_end+5000000 && cycle<packet_end+5200000,"invalid inter-byte timeout");
            }
            if(output.find("RECOVERY APP PASS\n")!=std::string::npos){
                check(!sending,"application started before end of packet");
                check(error_count==expected_errors,"wrong number of rejected packets");
                if(expect_flash)check(ready_count==0 && flash.commands!=0,"valid Flash unexpectedly entered recovery");
                else check(ready_count==expected_errors+1&&output.find("OK\n")!=std::string::npos,"missing ROM handoff acknowledgement");
                if(scenario=="strap" || scenario=="strap_44")check(flash.commands==0,"strap recovery accessed Flash");
                std::printf("BOOT_RECOVERY_PASS scenario=%s cycles=%llu first_uart=%llu attempts=%u errors=%u\n",scenario.c_str(),(unsigned long long)cycle,(unsigned long long)first_uart,ready_count,error_count);return 0;
            }
        }else{++stage;wait=864;}
    }
    throw std::runtime_error("recovery timeout");
}catch(const std::exception&e){std::fprintf(stderr,"BOOT_RECOVERY_FAIL %s\n",e.what());return 1;}}
