#include "Vrv32_muldiv.h"
#include "verilated.h"
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>
static uint32_t random32(uint32_t& s) {s^=s<<13;s^=s>>17;s^=s<<5;return s;}
static uint32_t reference(unsigned op,uint32_t a,uint32_t b) {
    int64_t sa=int32_t(a),sb=int32_t(b);
    switch(op) {
        case 0:return uint64_t(a)*b;
        case 1:return uint64_t(sa*sb)>>32;
        case 2:return uint64_t(sa*int64_t(b))>>32;
        case 3:return (uint64_t(a)*b)>>32;
        case 4:return b ? uint32_t(sa/sb) : ~0u;
        case 5:return b ? a/b : ~0u;
        case 6:return b ? uint32_t(sa%sb) : a;
        default:return b ? a%b : a;
    }
}
int main(int argc,char** argv) {
    Verilated::commandArgs(argc,argv);Vrv32_muldiv d;
    uint32_t rng=0x18247391;uint64_t checks=0,resets=0;
    unsigned minimum[8],maximum[8]={};std::fill(minimum,minimum+8,999);
    auto tick=[&]() {d.clk=0;d.eval();d.clk=1;d.eval();};
    d.reset=1;tick();d.reset=0;d.start=0;d.consume=0;
    auto test=[&](unsigned op,uint32_t a,uint32_t b) {
        uint32_t expected=reference(op,a,b);
        d.operation=op;d.a=a;d.b=b;d.start=1;tick();d.start=0;
        unsigned cycles=1;
        while(!d.ready && cycles<48) {tick();++cycles;}
        if(!d.ready || d.result!=expected) {
            std::fprintf(stderr,"MULDIV_FAIL op=%u a=%08x b=%08x result=%08x expected=%08x cycles=%u\n",op,a,b,d.result,expected,cycles);std::exit(1);
        }
        minimum[op]=std::min(minimum[op],cycles);maximum[op]=std::max(maximum[op],cycles);
        if(checks%127==0)for(unsigned hold=0;hold<5;++hold) {
            d.a=random32(rng);d.b=random32(rng);d.operation=random32(rng)&7;tick();
            if(!d.ready || d.result!=expected){std::fprintf(stderr,"MULDIV_FAIL backpressure\n");std::exit(1);}
        }
        d.consume=1;tick();d.consume=0;
        if(d.ready){std::fprintf(stderr,"MULDIV_FAIL consume\n");std::exit(1);}
        ++checks;
    };
    // Repeated negative SRT quotient digits exercise both two-bit streams.
    // This also detects a synthesis frontend widening a concatenated digit.
    for(unsigned op=4;op<8;++op)test(op,0xffffffffu,5);
    std::vector<uint32_t> edges={0,1,2,3,~0u,~1u,0x80000000,0x7fffffff};
    for(unsigned bit=0;bit<32;++bit)for(int delta=-1;delta<=1;++delta)edges.push_back((1u<<bit)+delta);
    for(auto a:edges)for(auto b:edges)for(unsigned op=0;op<8;++op)test(op,a,b);
    // Exhaustive 8-bit signed/unsigned subdomain, all eight operations.
    for(unsigned a=0;a<256;++a)for(unsigned b=0;b<256;++b)for(unsigned op=0;op<8;++op)
        test(op,(a&128)?0xffffff00u|a:a,(b&128)?0xffffff00u|b:b);
    for(unsigned n=0;n<200000;++n) {
        uint32_t a=random32(rng),b=random32(rng);
        if(n%3==0)b>>=random32(rng)&31;
        test(n&7,a,b);
        if(n%251==0) {
            d.a=random32(rng);d.b=random32(rng)|1;d.operation=n&7;d.start=1;tick();d.start=0;
            for(unsigned delay=0;delay<n%20;++delay)tick();
            d.reset=1;tick();d.reset=0;tick();
            if(d.ready){std::fprintf(stderr,"MULDIV_FAIL reset abort\n");return 1;}
            ++resets;
        }
    }
    std::printf("MULDIV_PASS transactions=%llu reset_aborts=%llu\n",(unsigned long long)checks,(unsigned long long)resets);
    for(unsigned op=0;op<8;++op)std::printf("LATENCY op=%u min=%u max=%u\n",op,minimum[op],maximum[op]);
}
