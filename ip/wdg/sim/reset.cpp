#include "Vecos_reset_ctrl.h"
#include "verilated.h"
#include <random>
#include <iostream>
#include <stdexcept>
#ifndef HOLD
#define HOLD 16
#endif
int main(int argc,char**argv){Verilated::commandArgs(argc,argv);Vecos_reset_ctrl d;unsigned left=HOLD,cause=1;uint64_t ticks=0;std::mt19937 r(321234);unsigned warm=0,cold=0,collide=0;
auto check=[&](){d.eval();if(d.sys_reset!=(d.cold_reset||left!=0)||d.cause!=cause)throw std::runtime_error("scoreboard tick="+std::to_string(ticks));};
auto step=[&](){d.clk=0;check();if(d.cold_reset){left=HOLD;cause=1;}else{if(d.wdg_req||d.sw_req){left=HOLD;warm++;}else if(left)left--;cause=(cause&~d.clear_cause)|(d.wdg_req?2:0)|(d.sw_req?4:0);if(d.clear_cause&&(d.wdg_req||d.sw_req))collide++;}d.clk=1;d.eval();d.clk=0;check();ticks++;};
try{d.clk=0;d.cold_reset=0;d.wdg_req=d.sw_req=d.clear_cause=0;d.eval();d.cold_reset=1;d.eval();step();d.cold_reset=0;
for(unsigned i=0;i<HOLD+5;i++)step();
// Every one-cycle request must extend reset for the full configured duration.
for(unsigned source=0;source<2;source++){d.wdg_req=!source;d.sw_req=source;step();d.wdg_req=d.sw_req=0;for(unsigned i=0;i<HOLD;i++)step();if(d.sys_reset)throw std::runtime_error("release");}
for(unsigned i=0;i<100000;i++){
 d.cold_reset=r()%1009==0;d.wdg_req=r()%127==0;d.sw_req=r()%149==0;d.clear_cause=r()&7;
 if(d.cold_reset){d.eval();left=HOLD;cause=1;cold++;}step();
 // A stopped clock cannot shorten an active reset.
 if(i%17==0)for(int j=0;j<5;j++)check();
}
if(!warm||!cold||!collide)throw std::runtime_error("coverage");
std::cout<<"RESET_PASS ticks="<<ticks<<" warm="<<warm<<" cold="<<cold<<" collisions="<<collide<<" hold="<<HOLD<<"\n";
}catch(const std::exception&e){std::cerr<<"RESET_FAIL "<<e.what()<<"\n";return 1;}}
