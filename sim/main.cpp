#include "Vminidemo.h"
#include "verilated.h"
#include "verilated_vcd_c.h"

#include <algorithm>
#include <cstdint>
#include <deque>
#include <fstream>
#include <iostream>
#include <iterator>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

#ifndef UART_CLKS_PER_BIT
#define UART_CLKS_PER_BIT 432
#endif
static_assert(UART_CLKS_PER_BIT >= 16 && UART_CLKS_PER_BIT <= 16 * 65535 &&
              UART_CLKS_PER_BIT % 16 == 0,
              "16550 UART clocks/bit must be a positive multiple of 16");

#include "spi_flash_model.h"

static std::string unhex(const std::string& s) {
    if(s.size()%2) throw std::runtime_error("odd hex length");
    std::string r;
    for(size_t i=0;i<s.size();i+=2) r+=char(std::stoul(s.substr(i,2),nullptr,16));
    return r;
}

// Sample UART at each bit's midpoint, including start and stop bits.
class UartReceiver {
    int stage = -1;
    unsigned remaining = 0;
    uint8_t byte = 0;
public:
    std::string received;
    void tick(bool tx) {
        if (stage == -1) {
            if (!tx) {
                stage = 0;
                remaining = UART_CLKS_PER_BIT / 2;
                byte = 0;
            }
            return;
        }
        if (--remaining != 0) return;
        if (stage == 0) {
            if (tx) throw std::runtime_error("UART invalid start bit");
        } else if (stage <= 8) {
            byte |= unsigned(tx) << (stage - 1);
        } else {
            if (!tx) throw std::runtime_error("UART invalid stop bit");
            received += char(byte);
            std::cout << char(byte) << std::flush;
            stage = -1;
            return;
        }
        ++stage;
        remaining = UART_CLKS_PER_BIT;
    }
};

int main(int argc, char** argv) {
    try {
        std::string flash_path = "build/hello.bin", trace_path, rx_bytes;
        uint64_t rx_at=15000, reset_at=0;
        std::string expected = "hello ecos\n";
        uint64_t max_cycles = 1000000;
        uint64_t half_period_ps = 10000;
        uint64_t flash_tclqv_ps = 5000;
        for (int i = 1; i < argc; ++i) {
            std::string arg = argv[i];
            if (arg == "--help") {
                std::cout << "Usage: Vminidemo [--flash image.bin] [--trace wave.vcd]\n"
                             "                 [--expect text-without-newline] [--max-cycles N]\n"
                             "                 [--half-period-ps N] [--flash-tclqv-ps N]\n";
                return 0;
            }
            if (i + 1 == argc) throw std::runtime_error("missing value for " + arg);
            const std::string value = argv[++i];
            if (arg == "--flash") flash_path = value;
            else if (arg == "--expect-hex") expected = unhex(value);
            else if (arg == "--rx-hex") rx_bytes = unhex(value);
            else if (arg == "--rx-at") rx_at = std::stoull(value);
            else if (arg == "--reset-at") reset_at = std::stoull(value);
            else if (arg == "--trace") trace_path = value;
            else if (arg == "--expect") expected = value + "\n";
            else if (arg == "--max-cycles") max_cycles = std::stoull(value);
            else if (arg == "--half-period-ps") half_period_ps = std::stoull(value);
            else if (arg == "--flash-tclqv-ps") flash_tclqv_ps = std::stoull(value);
            else throw std::runtime_error("unknown option: " + arg);
        }
        if (!half_period_ps) throw std::runtime_error("half-period must be nonzero");

        VerilatedContext context;
        context.commandArgs(argc, argv);
        context.traceEverOn(!trace_path.empty());
        Vminidemo dut{&context};
        std::unique_ptr<VerilatedVcdC> trace;
        if (!trace_path.empty()) {
            trace = std::make_unique<VerilatedVcdC>();
            dut.trace(trace.get(), 99);
            trace->open(trace_path.c_str());
            if (!trace->isOpen()) throw std::runtime_error("cannot open VCD file");
        }
        SpiFlash flash(flash_path);
        UartReceiver uart;
        dut.reset = 1;
        dut.uart_rx = 1;
        dut.spi_miso = 1;
        uint64_t complete_cycle = 0;
        bool passed = false;
        uint64_t cycle = 0;
        bool design_primed = false;
        for (; cycle < max_cycles && !context.gotFinish(); ++cycle) {
            dut.reset = cycle < 8 || (reset_at && cycle>=reset_at && cycle<reset_at+8);
            if(dut.reset) {uart=UartReceiver{};complete_cycle=0;}
            flash.allow_reset_abort=dut.reset;
            dut.uart_rx=1;
            if(cycle>=rx_at) {
                uint64_t offset=cycle-rx_at, frame=offset/(12*UART_CLKS_PER_BIT);
                unsigned bit=(offset%(12*UART_CLKS_PER_BIT))/UART_CLKS_PER_BIT;
                if(frame<rx_bytes.size()) {
                    if(bit==0) dut.uart_rx=0;
                    else if(bit<=8) dut.uart_rx=(uint8_t(rx_bytes[frame])>>(bit-1))&1;
                }
            }
            for (unsigned phase = 0; phase < 2; ++phase) {
                dut.clk = phase;
                if (design_primed)
                    dut.spi_miso = flash.update(dut.spi_cs_n, dut.spi_sck, dut.spi_mosi,
                                                context.time(), flash_tclqv_ps, 108);
                dut.eval();
                design_primed = true;
                dut.spi_miso = flash.update(dut.spi_cs_n, dut.spi_sck, dut.spi_mosi,
                                            context.time(), flash_tclqv_ps, 108);
                dut.eval();
                if (trace) trace->dump(context.time());
                context.timeInc(half_period_ps); // Precision is 1 ps.
            }
            if (dut.reset) continue;
            if (dut.fault) throw std::runtime_error("SoC bus fault");
            uart.tick(dut.uart_tx);
            if (expected.compare(0, uart.received.size(), uart.received) != 0)
                throw std::runtime_error("UART output differs from expected text");
            if (uart.received == expected) {
                if (!complete_cycle) complete_cycle = cycle;
                // Observe another whole frame to reject a trailing duplicate.
                if (cycle - complete_cycle >= 12 * UART_CLKS_PER_BIT) {
                    passed = true;
                    break;
                }
            }
        }
        dut.final();
        if (trace) trace->close();
        if (!passed) throw std::runtime_error("timeout waiting for UART output");
        if (!flash.reads || flash.first_address != 0)
            throw std::runtime_error("CPU did not boot at flash offset zero");
        uint64_t sequential_commands = 0;
        for (size_t i = 1; i < flash.command_addresses.size(); ++i)
            sequential_commands += flash.command_addresses[i] ==
                ((flash.command_addresses[i - 1] + 4) & 0xffffff);
        std::cerr << "PASS: UART matched; " << flash.reads << " SPI words in "
                  << flash.commands << " commands, "
                  << sequential_commands << " adjacent sequential commands, "
                  << cycle + 1 << " cycles; UART complete=" << complete_cycle+1 << "; first flash address = 0x0\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "\nFAIL: " << error.what() << '\n';
        return 1;
    }
}
