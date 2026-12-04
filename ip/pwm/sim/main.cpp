#include "Vecos_pwm.h"
#include "verilated.h"
#include <cstdint>
#include <random>
#include <iostream>
#include <stdexcept>
#ifndef W
#define W 16
#endif
static constexpr uint32_t mask=uint32_t((uint64_t(1)<<W)-1);
struct Model {
 uint32_t control=0,div=0,phase=0,period=0,count=0,cr[4]={0,0,0,0},out=0;bool pending=false;
 uint32_t read(unsigned a)const {if(a>=4&&a<=7)return cr[a-4];switch(a){case 0:return control;case 1:return div;case 2:return count;case 3:return period;case 8:case 9:return pending;default:return 0;}}
 void step(const Vecos_pwm&d){
  if(!d.resetn){*this=Model{};return;}
  bool wr=d.psel&&d.penable&&d.pwrite,rd=d.psel&&d.penable&&!d.pwrite;unsigned a=(d.paddr>>2)&15;
  bool on=(control&2)&&!(control&4),tick=phase==div;
  uint32_t limit=period?period-1:mask;bool terminal=count>=limit;
  bool event=on&&tick&&terminal&&(control&1);
  if((rd&&a==8)||(wr&&a==9&&(d.pwdata&1)))pending=false;if(event)pending=true;
  if(control&4)count=0;else if(on&&tick)count=terminal?0:(count+1)&mask;
  if(!on||tick||(wr&&a==1))phase=0;else phase=(phase+1)&mask;
  if(wr){if(a==0)control=d.pwdata&7;else if(a==1)div=d.pwdata&mask;else if(a==3)period=d.pwdata&mask;else if(a>=4&&a<=7)cr[a-4]=d.pwdata&mask;}
  out=0;if((control&2)&&!(control&4))for(int i=0;i<4;i++)if(count>=cr[i])out|=1u<<i;
 }
};
int main(int argc,char**argv){Verilated::commandArgs(argc,argv);Vecos_pwm d;Model m;uint64_t cycles=0,checks=0;std::mt19937 rng(argc>1?std::stoul(argv[1]):1305);
 auto check=[&](){uint32_t exp=d.psel&&d.penable&&!d.pwrite?m.read((d.paddr>>2)&15):0;
  if(d.prdata!=exp||d.pwm_o!=m.out||d.irq_o!=m.pending||!d.pready||d.pslverr)throw std::runtime_error("scoreboard cycle="+std::to_string(cycles));checks++;};
 auto tick=[&](){d.clk=0;d.eval();if(d.resetn)check();m.step(d);d.clk=1;d.eval();check();d.clk=0;d.eval();cycles++;};
 auto idle=[&](unsigned n){d.psel=0;while(n--)tick();};
 auto wr=[&](unsigned a,unsigned v){d.psel=1;d.penable=0;d.pwrite=1;d.paddr=a;d.pwdata=v;d.pstrb=15;tick();d.penable=1;tick();d.psel=0;};
 auto rd=[&](unsigned a){d.psel=1;d.penable=0;d.pwrite=0;d.paddr=a;tick();d.penable=1;d.eval();check();auto v=d.prdata;tick();d.psel=0;return v;};
 try{d.resetn=0;tick();d.resetn=1;idle(5);if(d.pwm_o)throw std::runtime_error("reset outputs not low");
 for(unsigned period:{0u,1u,2u,7u,mask})for(unsigned div:{0u,1u,5u,mask}){
  wr(0,4);idle(2);wr(4,div);wr(12,period);wr(16,0);wr(20,period/2);wr(24,period);wr(28,mask);wr(0,3);
  idle((div==mask)?2*(mask+1)+10:2000);(void)rd(8);(void)rd(32);wr(4,0);idle(10);
 }
 // Exercise full-width counter overflow with a cycle-count-independent check.
 wr(0,4);idle(2);wr(4,0);wr(12,0);wr(36,1);wr(0,3);idle(mask+2);
 if(!d.irq_o)throw std::runtime_error("full width overflow missing");
 // IRQ must not refire just because a divided counter holds its last value.
 if(W>=4){wr(0,4);idle(2);wr(4,7);wr(12,3);wr(0,3);idle(16);(void)rd(32);}
 // Period-one clear collision, new event wins.
 wr(0,4);idle(2);wr(4,0);wr(12,1);wr(0,3);idle(5);(void)rd(32);if(rd(36)!=1)throw std::runtime_error("IRQ collision");
 // Pin-only period/duty oracle independent of the cycle scoreboard.
 if(W>=8){wr(0,4);idle(2);wr(4,2);wr(12,40);wr(16,10);wr(0,3);idle(250);unsigned high=0,edges=0;bool prev=d.pwm_o&1;
  for(unsigned n=0;n<1200;n++){tick();bool bit=d.pwm_o&1;high+=bit;if(bit&&!prev)edges++;prev=bit;}
  if(high!=900||edges!=10)throw std::runtime_error("pin period/duty mismatch");}
 for(unsigned n=0;n<500000;n++){
  if(n%1024==0){wr(0,4);wr(4,rng()%8);wr(12,rng()%16);wr(0,3);}
  d.resetn=rng()%8192!=0;d.psel=rng()%4==0;d.penable=rng()&1;d.pwrite=rng()%4==0;d.paddr=(rng()%16)*4;d.pwdata=rng();d.pstrb=rng()&15;tick();
 }
 d.resetn=0;d.eval();m=Model{};check();tick();std::cout<<"PWM_PASS cycles="<<cycles<<" checks="<<checks<<" width="<<W<<"\n";
 }catch(const std::exception&e){std::cerr<<"PWM_FAIL "<<e.what()<<"\n";return 1;}}
