#ifdef ECOS_CHIP
#include "Vrv32_asic_top.h"
using Dut=Vrv32_asic_top;
#else
#include "Vrv32_soc.h"
using Dut=Vrv32_soc;
#endif
#include "verilated.h"
#include "../../sim/spi_flash_model.h"
#include <cstdio>
#include <stdexcept>
#include <string>

constexpr unsigned BIT_CYCLES=864;
struct Uart {
    int stage=-1;
    unsigned countdown=0;
    uint8_t byte=0;
    std::string output;
    void tick(bool tx) {
        if(stage<0) {if(!tx){stage=0;countdown=BIT_CYCLES/2;byte=0;}return;}
        if(--countdown)return;
        if(stage==0 && tx)throw std::runtime_error("bad UART start bit");
        if(stage>=1 && stage<=8)byte|=uint8_t(tx)<<(stage-1);
        if(stage==9) {
            if(!tx)throw std::runtime_error("bad UART stop bit");
            output+=char(byte);std::putchar(byte);std::fflush(stdout);stage=-1;return;
        }
        ++stage;countdown=BIT_CYCLES;
    }
};

int main(int argc,char**argv) {
    try {
        if(argc<2 || argc>3)throw std::runtime_error("usage: Vrv32_soc flash.bin [tclqv_ps]");
        uint64_t tclqv=argc==3 ? std::stoull(argv[2]) : 6000;
        VerilatedContext context;
        context.commandArgs(argc,argv);
        Dut dut{&context};
        SpiFlash flash(argv[1]);
        Uart uart;
        std::string expected="hello ecos rv32\nSRAM and C PASS\nRV32IMC PASS\nFlash PASS\nTimer and software IRQ PASS\nUART IRQ ready: q to quit\nZUART IRQ PASS\nbye ecos\n";
        bool primed=false;
        uint64_t send_start=0,done=0;
        unsigned send_index=0;
        const char input[]={'Z','q'};
        dut.uart_rx=1;dut.spi_miso=1;
        for(uint64_t cycle=0;cycle<10000000;++cycle) {
            dut.reset=cycle<12;
            if(!send_start && uart.output.find("q to quit\n")!=std::string::npos)send_start=cycle+BIT_CYCLES*3;
            if(send_start && cycle>=send_start && send_index<2) {
                uint64_t bit=(cycle-send_start)/BIT_CYCLES;
                if(bit==0)dut.uart_rx=0;
                else if(bit<=8)dut.uart_rx=(input[send_index]>>(bit-1))&1;
                else dut.uart_rx=1;
                if(bit>=12) {
                    ++send_index;
                    // Wait for the first byte to be echoed before sending quit.
                    if(send_index==1)send_start=cycle+BIT_CYCLES*20;
                }
            }
            for(unsigned phase=0;phase<2;++phase) {
                dut.clk=phase;
                if(primed)dut.spi_miso=flash.update(dut.spi_cs_n,dut.spi_sck,dut.spi_mosi,context.time(),tclqv,108);
                dut.eval();primed=true;
                dut.spi_miso=flash.update(dut.spi_cs_n,dut.spi_sck,dut.spi_mosi,context.time(),tclqv,108);
                dut.eval();
#ifdef ECOS_TIMED_SRAM
                const uint64_t next_edge=context.time()+5000;
                while(dut.eventsPending() && dut.nextTimeSlot()<next_edge) {
                    context.time(dut.nextTimeSlot());
                    dut.spi_miso=flash.update(dut.spi_cs_n,dut.spi_sck,dut.spi_mosi,context.time(),tclqv,108);
                    dut.eval();
                    dut.spi_miso=flash.update(dut.spi_cs_n,dut.spi_sck,dut.spi_mosi,context.time(),tclqv,108);
                    dut.eval();
                }
                context.time(next_edge);
#else
                context.timeInc(5000);
#endif
            }
            if(dut.reset)continue;
            if(dut.fault)throw std::runtime_error("CPU exception fault");
            uart.tick(dut.uart_tx);
            if(expected.compare(0,uart.output.size(),uart.output)!=0)throw std::runtime_error("unexpected UART output");
            if(uart.output==expected) {
                if(!done)done=cycle;
                if(cycle-done>12*BIT_CYCLES) {
                    if(flash.first_address!=0 || flash.reads<100)throw std::runtime_error("missing external Flash boot");
                    std::printf("SOC_RV32_PASS cycles=%llu flash_words=%llu commands=%llu tclqv_ps=%llu\n",
                        (unsigned long long)cycle,(unsigned long long)flash.reads,(unsigned long long)flash.commands,(unsigned long long)tclqv);
                    dut.final();return 0;
                }
            }
        }
        throw std::runtime_error("timeout");
    } catch(const std::exception& e) {std::fprintf(stderr,"SOC_RV32_FAIL %s\n",e.what());return 1;}
}
