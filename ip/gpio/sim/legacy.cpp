#include "Vecos_gpio.h"
#include "verilated.h"
#include <cstdio>
#include <stdexcept>
int main(){
 Vecos_gpio d;auto tick=[&](){d.clk=0;d.eval();d.clk=1;d.eval();d.clk=0;d.eval();};
 auto idle=[&](){d.psel=0;for(int i=0;i<8;i++)tick();};
 auto wr=[&](unsigned a,unsigned v){d.paddr=a;d.pwdata=v;d.pstrb=15;d.pwrite=1;d.psel=1;d.penable=0;tick();d.penable=1;tick();idle();};
 auto rd=[&](unsigned a){d.paddr=a;d.pwrite=0;d.psel=1;d.penable=0;tick();d.penable=1;d.eval();auto v=d.prdata;tick();idle();return v;};
 d.resetn=0;tick();d.resetn=1;idle();wr(0x14,3);wr(0x0c,3);
 d.gpio_i=1;idle();d.gpio_i=3;idle();
 if(rd(0x18)!=1)return 1;
 std::puts("GPIO_LEGACY_REPRODUCED later_pin_edge_is_lost_while_another_is_pending");
}
