#ifdef ECOS_CHIP
#include "Vrv32_asic_test.h"
using Dut=Vrv32_asic_test;
#else
#include "Vrv32_soc.h"
using Dut=Vrv32_soc;
#endif
#include "verilated.h"
#include "../../sim/spi_flash_model.h"
#include "../../ip/i2c/sim/i2c_bus.h"
#include <cstdio>
#include <stdexcept>
#include <string>

struct Uart {
    unsigned bit_cycles;
    int stage=-1;
    unsigned countdown=0;
    uint8_t byte=0;
    std::string output;
    explicit Uart(unsigned cycles):bit_cycles(cycles) {}
    void tick(bool tx) {
        if(stage<0) {if(!tx){stage=0;countdown=bit_cycles/2;byte=0;}return;}
        if(--countdown)return;
        if(stage==0 && tx)throw std::runtime_error("bad UART start bit");
        if(stage>=1 && stage<=8)byte|=uint8_t(tx)<<(stage-1);
        if(stage==9) {
            if(!tx)throw std::runtime_error("bad UART stop bit");
            output+=char(byte);std::putchar(byte);std::fflush(stdout);stage=-1;return;
        }
        ++stage;countdown=bit_cycles;
    }
};

int main(int argc,char**argv) {
    try {
        if(argc<2 || argc>5)throw std::runtime_error("usage: Vrv32_soc flash.bin [tclqv_ps [half_period_ps [uart_bit_cycles]]]");
        uint64_t tclqv=argc>=3 ? std::stoull(argv[2]) : 6000;
        uint64_t half_period=argc>=4 ? std::stoull(argv[3]) : 5000;
        unsigned bit_cycles=argc>=5 ? std::stoul(argv[4]) : 864;
        if(half_period<1000 || half_period>100000 || bit_cycles<16 || bit_cycles>100000)
            throw std::runtime_error("clock/UART configuration out of supported simulation range");
        VerilatedContext context;
        // These models use one simulation thread; avoid a host-wide thread pool.
        context.threads(1);
        context.commandArgs(argc,argv);
        Dut dut{&context};
        SpiFlash flash(argv[1]);
        Uart uart(bit_cycles);
        I2cBus i2c;i2c.stretch_every=5;i2c.stretch_ps=1800000;
        std::string expected="WDG feed PASS\nWDG timeout armed\nWDG reboot PASS\nSoftware reset armed\nSoftware reboot PASS\nhello ecos rv32\nSRAM and C PASS\nRV32IMC PASS\nFlash PASS\nTimer and software IRQ PASS\nI2C read/write and IRQ PASS\nGPIO and IRQ PASS\nGPIO PINMUX PASS\nTimer capture ready\nAPB Timer and capture PASS\nPWM capture ready\nPWM capture loopback PASS\nUART IRQ ready: q to quit\nZUART IRQ PASS\nbye ecos\n";
        bool primed=false;
        uint64_t send_start=0,done=0,first_uart_cycle=0,capture_start=0,pwm_start=0,pwm_rise=0,pwm_fall=0;
        unsigned pwm_periods=0;bool previous_pwm=false;
        unsigned send_index=0;
        const char input[]={'Z','q'};
        dut.gpio_i=0xa0;dut.uart_rx=1;dut.spi_miso=1;dut.i2c_scl_i=1;dut.i2c_sda_i=1;
        // Establish an explicit reset edge while the clock is low.
        // Starting high alone need not trigger the chip reset synchronizer.
        dut.clk=0;dut.reset=0;dut.eval();
        dut.reset=1;dut.eval();
        for(uint64_t cycle=0;cycle<20000000;++cycle) {
            dut.reset=cycle<12;
            if(!send_start && uart.output.find("q to quit\n")!=std::string::npos)send_start=cycle+bit_cycles*3;
            if(send_start && cycle>=send_start && send_index<2) {
                uint64_t bit=(cycle-send_start)/bit_cycles;
                if(bit==0)dut.uart_rx=0;
                else if(bit<=8)dut.uart_rx=(input[send_index]>>(bit-1))&1;
                else dut.uart_rx=1;
                if(bit>=12) {
                    ++send_index;
                    // Wait for the first byte to be echoed before sending quit.
                    if(send_index==1)send_start=cycle+bit_cycles*20;
                }
            }
            if(!capture_start && uart.output.find("Timer capture ready\n")!=std::string::npos)capture_start=cycle+1;
            if(!pwm_start && uart.output.find("PWM capture ready\n")!=std::string::npos)pwm_start=cycle+1;
            unsigned external_gpio=0xa0;
            if(capture_start && cycle>=capture_start){
                uint64_t n=cycle-capture_start;
                external_gpio=0x20|((n%64<24)?0x80:0)|((n%40<13)?0x40:0);
            }
            if(pwm_start && cycle>=pwm_start)external_gpio=(external_gpio&~0x80u)|((dut.gpio_o&2)?0x80:0);
            for(unsigned phase=0;phase<2;++phase) {
                dut.clk=phase;
                if(primed)dut.spi_miso=flash.update(dut.spi_cs_n,dut.spi_sck,dut.spi_mosi,context.time(),tclqv,108);
                dut.eval();primed=true;
                i2c.update(context.time(),dut.i2c_scl_release,dut.i2c_sda_release,dut.reset);
                dut.i2c_scl_i=i2c.scl;dut.i2c_sda_i=i2c.sda;dut.gpio_i=(dut.gpio_o & dut.gpio_oe) | (external_gpio & ~dut.gpio_oe);dut.eval();
                dut.spi_miso=flash.update(dut.spi_cs_n,dut.spi_sck,dut.spi_mosi,context.time(),tclqv,108);
                dut.eval();
#ifdef ECOS_TIMED_SRAM
                const uint64_t next_edge=context.time()+half_period;
                while(dut.eventsPending() && dut.nextTimeSlot()<next_edge) {
                    context.time(dut.nextTimeSlot());
                    dut.spi_miso=flash.update(dut.spi_cs_n,dut.spi_sck,dut.spi_mosi,context.time(),tclqv,108);
                    dut.eval();
                    dut.spi_miso=flash.update(dut.spi_cs_n,dut.spi_sck,dut.spi_mosi,context.time(),tclqv,108);
                    dut.eval();
                }
                context.time(next_edge);
#else
                context.timeInc(half_period);
#endif
            }
            if(dut.reset)continue;
            if(pwm_start && cycle>pwm_start+240){
                if((dut.gpio_oe&0x1e)!=0x1e)throw std::runtime_error("PWM pin direction mismatch");
                bool pin=dut.gpio_o&2;
                if(pin&&!previous_pwm){if(pwm_rise && cycle-pwm_rise!=120)throw std::runtime_error("PWM pin period mismatch");pwm_rise=cycle;++pwm_periods;}
                if(!pin&&previous_pwm){if(pwm_rise && cycle-pwm_rise!=90)throw std::runtime_error("PWM pin high mismatch");pwm_fall=cycle;}
                if(!(dut.gpio_o&8)||(dut.gpio_o&16))throw std::runtime_error("PWM 0/100 duty endpoint mismatch");
            }
            previous_pwm=dut.gpio_o&2;
            if(dut.fault)throw std::runtime_error("CPU exception fault");
            if(!dut.uart_tx && !first_uart_cycle)first_uart_cycle=cycle;
            uart.tick(dut.uart_tx);
            if(expected.compare(0,uart.output.size(),uart.output)!=0)throw std::runtime_error("unexpected UART output");
            if(uart.output==expected) {
                if(!done)done=cycle;
                if(cycle-done>12*bit_cycles) {
                    if(pwm_periods<10 || !pwm_fall)throw std::runtime_error("missing PWM pin coverage");
                    if(i2c.starts<3 || !i2c.restarts || !i2c.stretches || i2c.transmitted.size()!=16)
                        throw std::runtime_error("missing I2C integration coverage");
                    for(unsigned i=0;i<16;++i)if(i2c.memory[0x40+i]!=uint8_t(i*17+3))
                        throw std::runtime_error("I2C target scoreboard mismatch");
                    if(flash.first_address!=0 || flash.reads<100)throw std::runtime_error("missing external Flash boot");
                    std::printf("SOC_RV32_PASS cycles=%llu flash_words=%llu commands=%llu tclqv_ps=%llu half_period_ps=%llu uart_bit_cycles=%u first_uart_cycle=%llu\n",
                        (unsigned long long)cycle,(unsigned long long)flash.reads,(unsigned long long)flash.commands,(unsigned long long)tclqv,
                        (unsigned long long)half_period,bit_cycles,(unsigned long long)first_uart_cycle);
                    dut.final();return 0;
                }
            }
        }
        throw std::runtime_error("timeout");
    } catch(const std::exception& e) {std::fprintf(stderr,"SOC_RV32_FAIL %s\n",e.what());return 1;}
}
