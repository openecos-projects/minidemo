#include "Vreceiver_test.h"
#include "verilated.h"
#include <cstdio>
#include <random>
#include <stdexcept>
static void check(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
int main(){try{
 VerilatedContext c;c.threads(1);Vreceiver_test d{&c};std::mt19937 random(917);
 unsigned cycle=0,pulses=0;d.clk=0;d.reset=0;d.rx=1;d.enable=0;d.lcr=0;d.pop=0;d.fifo_reset=0;d.mask=0;d.eval();
 auto step=[&](){
  d.clk=0;d.eval();c.timeInc(5000);d.clk=1;d.eval();c.timeInc(5000);++cycle;
  if(!d.reset){
   check(d.rtl_push==d.gate_push,"RX push cycle mismatch");
   check(d.rtl_count==d.gate_count,"RX FIFO count mismatch");
   check(!d.rtl_count||d.rtl_data==d.gate_data,"RX FIFO data mismatch");
   check(d.rtl_timeout==d.gate_timeout&&d.rtl_error==d.gate_error&&d.rtl_overrun==d.gate_overrun,"RX status mismatch");
   check(d.rtl_push==d.reference_push&&d.rtl_count==d.reference_count&&d.rtl_state==d.reference_state,"RTL effective behavior changed");
   check(!d.rtl_count||d.rtl_data==d.reference_data,"RTL reference data mismatch");
   pulses+=d.rtl_push;
  }
 };
 for(unsigned lcr=0;lcr<64;lcr++){
  d.reset=1;d.lcr=lcr;for(unsigned n=0;n<8;n++)step();d.reset=0;
  // At least three frames at each of the 64 format combinations.
  unsigned divisor=1+(lcr%7),bits=5+(lcr&3);
  auto bit=[&](bool value,unsigned ticks){d.rx=value;for(unsigned n=0;n<ticks*divisor;n++){d.enable=cycle%divisor==0;d.pop=d.rtl_count&&random()%41==0;step();}};
  bit(1,32);
  for(unsigned frame=0;frame<4;frame++){
   unsigned data=random()&((1u<<bits)-1);bit(0,16);unsigned parity=0;
   for(unsigned i=0;i<bits;i++){bool v=(data>>i)&1;parity^=v;bit(v,16);}
   if(lcr&8)bit((lcr&32)?!(lcr&16):((lcr&16)?parity:!parity),16);
   bit(1,(lcr&4)?(bits==5?24:32):16);bit(1,24);
  }
  bit(0,256);bit(1,80); // break followed by recovery
 }
 for(unsigned n=0;n<150000;n++){
  d.reset=random()%997==0;d.enable=random()%3==0;
  if(random()%5==0)d.rx=random()&1;
  if(random()%131==0)d.lcr=random()&63;
  d.pop=random()%13==0;d.fifo_reset=random()%401==0;d.mask=random()%53==0;step();
 }
 check(pulses>200,"missing receive coverage");std::printf("UART_CYCLE_MAPPING_PASS cycles=%u pushes=%u formats=64\n",cycle,pulses);return 0;
}catch(const std::exception&e){std::fprintf(stderr,"UART_CYCLE_MAPPING_FAIL %s\n",e.what());return 1;}}
