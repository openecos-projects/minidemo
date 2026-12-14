#include "Vrv32_soc.h"
#include "verilated.h"
#include "../../sim/spi_flash_model.h"
#include <cstdio>
#include <stdexcept>
#include <string>
int main(int argc,char**argv){try{
    if(argc!=2)throw std::runtime_error("expected flash image");
    VerilatedContext context;context.threads(1);Vrv32_soc d{&context};SpiFlash flash(argv[1]);
    d.clk=0;d.reset=0;d.uart_rx=d.spi_miso=1;
#ifdef BENCH_HAS_I2C
    d.i2c_scl_i=d.i2c_sda_i=1;
#endif
#ifdef BENCH_HAS_GPIO
    d.gpio_i=0;
#endif
    d.eval();d.reset=1;d.eval();
    std::string output;int stage=-1;unsigned wait=0;uint8_t byte=0;uint64_t first=0;
    for(uint64_t cycle=0;cycle<50000000;cycle++){
        d.reset=cycle<12;
        for(unsigned phase=0;phase<2;phase++){
            d.clk=phase;d.spi_miso=flash.update(d.spi_cs_n,d.spi_sck,d.spi_mosi,context.time(),7000,108);d.eval();
            d.spi_miso=flash.update(d.spi_cs_n,d.spi_sck,d.spi_mosi,context.time(),7000,108);d.eval();context.timeInc(5000);
        }
        if(d.reset)continue;if(d.fault)throw std::runtime_error("CPU fault");
        if(stage<0){if(!d.uart_tx){stage=0;wait=432;byte=0;if(!first)first=cycle;}continue;}
        if(--wait)continue;
        if(stage==0&&d.uart_tx)throw std::runtime_error("UART start error");
        if(stage>=1&&stage<=8)byte|=uint8_t(d.uart_tx)<<(stage-1);
        if(stage==9){
            if(!d.uart_tx)throw std::runtime_error("UART stop error");
            output+=char(byte);std::putchar(byte);stage=-1;
            if(output.find("BENCH FAIL")!=std::string::npos)throw std::runtime_error("firmware failure");
            if(output.find("BENCH PASS\n")!=std::string::npos){std::printf("BENCH_HOST_PASS first_uart=%llu cycles=%llu flash_words=%llu commands=%llu\n",(unsigned long long)first,(unsigned long long)cycle,(unsigned long long)flash.reads,(unsigned long long)flash.commands);return 0;}
        }else{++stage;wait=864;}
    }
    throw std::runtime_error("timeout");
}catch(const std::exception&e){std::fprintf(stderr,"BENCH_HOST_FAIL %s\n",e.what());return 1;}}
