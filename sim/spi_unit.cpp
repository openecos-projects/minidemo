#include "Vspi_flash.h"
#include "verilated.h"
#include "spi_flash_model.h"
#include <iomanip>

// Real APB requests, a pin-only flash, and deterministic nontrivial data.
// The same driver exercises the legacy and fast controllers.
int main(int argc, char** argv) {
    try {
        const uint64_t half_ps = argc > 1 ? std::stoull(argv[1]) : 10000;
        const uint64_t delay_ps = argc > 2 ? std::stoull(argv[2]) : 5000;
        const unsigned warmup_cycles = argc > 3 ? std::stoul(argv[3]) : 0;
        if (!half_ps) throw std::runtime_error("zero clock period");
        std::vector<uint8_t> data(1u << 24);
        uint32_t rng = 0xeca501;
        for (auto& byte : data) {
            rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5;
            byte = rng >> 24;
        }
        const std::string path = "build/spi-unit.bin";
        { std::ofstream out(path, std::ios::binary);
          out.write(reinterpret_cast<const char*>(data.data()), data.size()); }
        SpiFlash flash(path);
        VerilatedContext context;
        context.commandArgs(argc, argv);
        Vspi_flash dut{&context};
        dut.pclk = 0; dut.presetn = 0; dut.psel = 0; dut.penable = 0;
        dut.paddr = 0; dut.pwrite = 0; dut.pwdata = 0; dut.pwstrb = 0;
        dut.spi_miso = 1;
        dut.eval();
        uint64_t cycles = 0;
        uint32_t sampled_data = 0;
        auto update_flash = [&] {
            dut.spi_miso = flash.update(dut.spi_cs & 1, dut.spi_clk,
                dut.spi_mosi, context.time(), delay_ps, 108);
        };
        auto tick = [&]() {
            bool handshake = false;
            for (unsigned phase = 0; phase < 2; ++phase) {
                update_flash();
                dut.eval();
                if (phase) {
                    handshake = dut.psel && dut.penable && dut.pready;
                    sampled_data = dut.prdata;
                    if (handshake && dut.pslverr)
                        throw std::runtime_error("unexpected APB error");
                }
                dut.pclk = phase;
                dut.eval(); update_flash(); dut.eval();
                context.timeInc(half_ps);
            }
            ++cycles;
            return handshake;
        };
        for (int i=0; i<8; ++i) tick();
        dut.presetn = 1;
        for (unsigned i=0; i<warmup_cycles; ++i) tick();
        auto read = [&](uint32_t addr, unsigned idle = 0) {
            dut.psel = 0; dut.penable = 0;
            for (unsigned i=0; i<idle; ++i) tick();
            dut.psel = 1; dut.penable = 0; dut.paddr = 0x40000000 | addr;
            tick(); // APB setup
            dut.penable = 1;
            const auto start = cycles;
            while (!tick())
                if (cycles - start > 2000) throw std::runtime_error("APB timeout");
            uint32_t expected = 0;
            for (unsigned b=0; b<4; ++b)
                expected |= uint32_t(data[(addr+b)&0xffffff]) << (8*b);
            if (sampled_data != expected) {
                std::cerr << "addr=" << std::hex << addr << " got=" << sampled_data
                          << " expected=" << expected << std::dec << '\n';
                throw std::runtime_error("APB data mismatch");
            }
            dut.psel = 0; dut.penable = 0;
            return cycles - start;
        };
        const uint64_t first = read(0);
        const uint64_t seq_start = cycles, commands_start = flash.commands;
        uint64_t seq_max = 0;
        for (uint32_t i=1; i<=256; ++i)
            seq_max = std::max(seq_max, read(i*4));
        const uint64_t seq_cycles = cycles - seq_start;
        const uint64_t seq_commands = flash.commands - commands_start;
        uint64_t random_total = 0, random_max = 0;
        for (unsigned i=0; i<256; ++i) {
            rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5;
            const auto latency = read(rng & 0xfffffc, i % 11);
            random_total += latency;
            random_max = std::max(random_max, latency);
        }
        for (uint32_t a : {0xfffff8u, 0xfffffcu, 0u, 4u, 4u, 8u, 0x100u}) read(a, 3);
        dut.final();
        std::cout << std::fixed << std::setprecision(3)
                  << "PASS SCK=" << 250000.0/half_ps << "MHz delay=" << delay_ps
                  << "ps first_access=" << first << " sequential_access_max=" << seq_max
                  << " warmup_cycles=" << warmup_cycles
                  << " sequential_cycles_per_word=" << seq_cycles/256.0
                  << " sequential_new_commands=" << seq_commands
                  << " random_access_mean=" << random_total/256.0
                  << " random_access_max=" << random_max
                  << " words=" << flash.reads << " commands=" << flash.commands << '\n';
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << '\n';
        return 1;
    }
}
