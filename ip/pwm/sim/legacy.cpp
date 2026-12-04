#include "Vecos_pwm.h"
#include "verilated.h"
#include <iostream>
int main(){Vecos_pwm d;
 auto tick=[&](){d.clk=0;d.eval();d.clk=1;d.eval();d.clk=0;d.eval();};
 auto idle=[&](int n){d.psel=0;while(n--)tick();};
 auto wr=[&](unsigned a,unsigned v){d.paddr=a;d.pwdata=v;d.pwrite=1;d.psel=1;d.penable=0;tick();d.penable=1;tick();d.psel=0;};
 auto rd=[&](unsigned a){d.paddr=a;d.pwrite=0;d.psel=1;d.penable=0;tick();d.penable=1;d.eval();unsigned v=d.prdata;tick();d.psel=0;return v;};
 d.resetn=0;tick();d.resetn=1;idle(40);
 if(d.pwm_o!=15)return 1;
 wr(4,31);idle(300);wr(12,2);wr(0,3);
 for(int n=0;n<2000&&!d.irq_o;n++)tick();
 if(!d.irq_o)return 2;
 if(rd(32)!=1)return 3;
 idle(4);if(rd(32)!=1)return 4;
 std::cout<<"PWM_LEGACY_REPRODUCED disabled_outputs_high_and_terminal_level_retriggers_irq\n";
}
