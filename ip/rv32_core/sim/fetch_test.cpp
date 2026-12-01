#include "Vrv32_fetch.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <stdexcept>

static uint32_t random32(uint32_t &s) {
    s ^= s << 13; s ^= s >> 17; s ^= s << 5; return s;
}
static uint32_t data(uint32_t pc) { return pc ^ 0x83ad197b; }
static bool error(uint32_t pc) { return ((pc >> 2) % 31) == 7; }

int main(int argc, char **argv) {
    Verilated::commandArgs(argc, argv);
    uint64_t total_retired=0, total_redirects=0, held_redirects=0, total_resets=0;
    for (uint32_t seed=1; seed<=32; ++seed) {
        Vrv32_fetch d;
        uint32_t rng=seed, bus_pc=0, expected=0x30000000, held_address=0;
        bool bus_pending=false, response_held=false, request_held=false;
        uint64_t ideal_retired=0;
        for (unsigned cycle=0; cycle<50000; ++cycle) {
            uint32_t r=random32(rng);
            bool ideal=cycle>2 && cycle<1000;
            bool reset=cycle<2 || (cycle>=1000 && (r & 8191)==0);
            bool redirect=cycle>=1000 && (r & 31)==1 && !reset;
            d.clk=0; d.reset=reset; d.redirect=redirect;
            d.redirect_pc=random32(rng) & ~3u;
            d.req_ready=ideal || (r & 15)==2 || (r & 15)==3;
            d.inst_ready=ideal || (r & 128);
            d.rsp_valid=!reset && bus_pending && (response_held || ideal || (r & 0x300)==0x100);
            d.rsp_data=data(bus_pc); d.rsp_error=error(bus_pc);
            d.eval();
            auto fail=[&](const char *why) {
                std::fprintf(stderr,"FETCH_FAIL seed=%u cycle=%u %s pc=%08x expected=%08x\n",
                             seed,cycle,why,d.inst_pc,expected); std::exit(1);
            };
            if (reset) {
                bus_pending=false; response_held=false; request_held=false;
                expected=0x30000000; ++total_resets;
                if (d.req_valid || d.rsp_ready || d.inst_valid) fail("activity during reset");
            } else {
                if (request_held && (!d.req_valid || d.req_addr!=held_address)) fail("request changed under backpressure");
                if (redirect) {
                    expected=d.redirect_pc; ++total_redirects;
                    held_redirects+=request_held;
                } else if (d.inst_valid && d.inst_ready) {
                    if (d.inst_pc!=expected || d.inst_data!=data(expected) || d.inst_error!=error(expected))
                        fail("instruction sequence/data/error");
                    expected+=4; ++total_retired;
                    ideal_retired+=ideal;
                }
                if (d.rsp_valid && d.rsp_ready) {
                    if (!bus_pending) fail("unsolicited response");
                    bus_pending=false;
                }
                response_held=d.rsp_valid && !d.rsp_ready;
                request_held=d.req_valid && !d.req_ready;
                held_address=d.req_addr;
                if (d.req_valid && d.req_ready) {
                    if (bus_pending) fail("more than one accepted request in flight");
                    bus_pending=true; bus_pc=d.req_addr;
                }
            }
            d.clk=1; d.eval();
        }
        if (ideal_retired<990) throw std::runtime_error("fetch throughput below one instruction/cycle");
        d.final();
    }
    if (held_redirects<1000 || total_retired<100000) return 1;
    std::printf("FETCH_PASS cycles=1600000 instructions=%llu redirects=%llu held_redirects=%llu resets=%llu\n",
                (unsigned long long)total_retired,(unsigned long long)total_redirects,
                (unsigned long long)held_redirects,(unsigned long long)total_resets);
}
