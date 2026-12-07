#include "Vecos_wdg.h"
#include "verilated.h"
#include <iostream>
#include <stdexcept>
int main(){Vecos_wdg d;auto cycle=[&](){d.clk=0;d.eval();d.clk=1;d.eval();};auto idle=[&](int n){d.psel=d.penable=0;while(n--)cycle();};
auto reset=[&](){d.resetn=0;d.rtc_i=0;idle(5);d.resetn=1;idle(20);};auto write=[&](int a,unsigned v){d.psel=d.penable=d.pwrite=1;d.paddr=a*4;d.pwdata=v;d.pstrb=15;cycle();idle(1);};auto cfg=[&](int a,unsigned v){write(5,0x5f3759df);write(a,v);};
try{
 reset();cfg(3,1);cfg(0,7);idle(10);if(!d.reset_req)throw std::runtime_error("missing no-tick expiry");
 reset();cfg(3,32);cfg(0,7);d.rtc_i=1;idle(45);if(!d.reset_req)throw std::runtime_error("missing high-level repeated tick");
 reset();cfg(3,100);cfg(6,1);cfg(0,5);idle(1000);if(d.reset_req)throw std::runtime_error("missing held-feed masking");
 std::cout<<"WDG_LEGACY_REPRODUCED no_tick_expiry high_level_repeat sticky_feed\n";
}catch(const std::exception&e){std::cerr<<e.what()<<"\n";return 1;}}
