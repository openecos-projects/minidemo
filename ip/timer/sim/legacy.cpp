#include "Vecos_timer.h"
#include "verilated.h"
#include <iostream>
int main(){Vecos_timer d;
 auto tick=[&](){d.clk=0;d.eval();d.clk=1;d.eval();d.clk=0;d.eval();};
 auto idle=[&](int n){d.psel=0;while(n--)tick();};
 auto wr=[&](unsigned a,unsigned v){d.paddr=a;d.pwdata=v;d.pwrite=1;d.psel=1;d.penable=0;tick();d.penable=1;tick();d.psel=0;};
 auto rd=[&](unsigned a){d.paddr=a;d.pwrite=0;d.psel=1;d.penable=0;tick();d.penable=1;d.eval();unsigned v=d.prdata;tick();d.psel=0;return v;};
 d.resetn=0;tick();d.resetn=1;idle(40);wr(12,0);wr(0,15);idle(10);d.exclk_i=1;idle(20);
 if(rd(16)!=1)return 1;idle(20);if(rd(16)!=1)return 2;
 std::cout<<"TIMER_LEGACY_REPRODUCED held_external_high_retriggers_without_new_edge\n";
}
