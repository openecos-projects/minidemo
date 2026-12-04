#include "Vecos_plic.h"
#include <cstdio>
#include <stdexcept>
int main(){try{Vecos_plic d;d.clk=0;d.resetn=0;d.psel=0;d.penable=0;d.irq_i=0;d.pstrb=15;
 auto tick=[&](){d.clk=0;d.eval();d.clk=1;d.eval();};
 auto idle=[&](int n){while(n--)tick();};idle(4);d.resetn=1;idle(10);
 auto write=[&](unsigned a,unsigned v){d.paddr=a;d.pwdata=v;d.pwrite=1;d.psel=1;d.penable=0;tick();d.penable=1;tick();d.psel=0;d.penable=0;idle(10);};
 auto read=[&](unsigned a){d.paddr=a;d.pwrite=0;d.psel=1;d.penable=0;tick();d.penable=1;d.clk=0;d.eval();unsigned v=d.prdata;tick();d.psel=0;d.penable=0;idle(10);return v;};
 write(0,15);write(8,0x110);write(0x1c,6);d.irq_i=6;idle(20);d.irq_i=0;idle(10);
 if(read(0x24)!=1||read(0x24)!=2)throw std::runtime_error("legacy stimulus failed");
 write(0x24,1);d.irq_i=2;idle(30);
 if(read(0x24)!=0)throw std::runtime_error("expected last-claim completion restriction absent");
 std::puts("PLIC_LEGACY_REPRODUCED completion_of_earlier_claim_is_ignored");return 0;
}catch(const std::exception&e){std::fprintf(stderr,"%s\n",e.what());return 1;}}
