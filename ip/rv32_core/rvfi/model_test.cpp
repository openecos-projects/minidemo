#include "Vmodel_test.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <stdexcept>
#include <vector>
uint32_t ref(unsigned op,uint32_t a,uint32_t b) {
    int64_t sa=int32_t(a),sb=int32_t(b);
    switch(op) {
    case 0:return uint64_t(a)*b;
    case 1:return uint64_t(sa*sb)>>32;
    case 2:return uint64_t(sa*int64_t(b))>>32;
    case 3:return (uint64_t(a)*b)>>32;
    case 4:return b?uint32_t(sa/sb):~0u;
    case 5:return b?a/b:~0u;
    case 6:return b?uint32_t(sa%sb):a;
    default:return b?a%b:a;
    }
}
uint32_t rnd(uint32_t& s){s^=s<<13;s^=s>>17;s^=s<<5;return s;}
int main(int argc,char** argv) {
    Verilated::commandArgs(argc,argv);Vmodel_test d;
    uint64_t checks=0,old_div_mismatches=0,old_rem_mismatches=0;
    auto test=[&](uint32_t a,uint32_t b) {
        d.a=a;d.b=b;d.eval();
        for(unsigned op=0;op<8;++op) {
            if(d.value[op]!=ref(op,a,b)) {
                std::fprintf(stderr,"MODEL_FAIL op=%u a=%08x b=%08x got=%08x expected=%08x\n",op,a,b,d.value[op],ref(op,a,b));
                throw std::runtime_error("derived RVFI model differs from integer reference");
            }
            ++checks;
        }
        old_div_mismatches+=d.original_div!=ref(4,a,b);
        old_rem_mismatches+=d.original_rem!=ref(6,a,b);
    };
    test(1,~0u);
    if(d.original_div!=0 || d.value[4]!=~0u)throw std::runtime_error("DIV reproducer changed");
    test(~0u,2);
    if(d.original_rem!=1 || d.value[6]!=~0u)throw std::runtime_error("REM reproducer changed");
    for(unsigned a=0;a<256;++a)for(unsigned b=0;b<256;++b)
        test(uint32_t(int32_t(int8_t(a))),uint32_t(int32_t(int8_t(b))));
    std::vector<uint32_t> edge={0,1,2,3,~0u,~1u,0x80000000,0x7fffffff};
    for(unsigned bit=0;bit<32;++bit)for(int delta=-1;delta<=1;++delta)edge.push_back((1u<<bit)+delta);
    for(auto a:edge)for(auto b:edge)test(a,b);
    uint32_t seed=0xc551525;
    for(unsigned n=0;n<50000;++n){uint32_t a=rnd(seed),b=rnd(seed);test(a,b);}
    if(!old_div_mismatches || !old_rem_mismatches)throw std::runtime_error("missing original failures");
    std::printf("MODEL_PASS checks=%llu original_div_mismatches=%llu original_rem_mismatches=%llu\n",
       (unsigned long long)checks,(unsigned long long)old_div_mismatches,(unsigned long long)old_rem_mismatches);
}
