#include "Vecos_wdg.h"
#include "verilated.h"
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <random>
#include <stdexcept>
#ifndef CW
#define CW 32
#endif
#ifndef PW
#define PW 20
#endif
static constexpr uint64_t MOD=uint64_t(1)<<CW, PMOD=uint64_t(1)<<PW;
struct Model {
 uint32_t ctrl=0,div=0,phase=0,cmp=0,count=0;bool key=0,alarm=0,meta=0,sync=0,prev=0;
 uint64_t events=0,feeds=0,blocked=0,errors=0,clear_events=0;
 bool legal(const Vecos_wdg& d){unsigned a=(d.paddr>>2)&15;return !(d.paddr&3)&&a<=6&&(!d.pwrite||(d.pstrb==15&&a!=2&&a!=4));}
 uint32_t value(unsigned a){switch(a){case 0:return ctrl;case 1:return div;case 2:return count;case 3:return cmp;case 4:return alarm;case 5:return key?0x5f3759df:0;default:return 0;}}
 void edge(const Vecos_wdg& d){
  if(!d.resetn){ctrl=div=phase=cmp=count=0;key=alarm=meta=sync=prev=0;return;}
  unsigned a=(d.paddr>>2)&15;bool valid=d.psel&&d.penable&&legal(d),wr=valid&&d.pwrite,rd=valid&&!d.pwrite;
  bool restart=wr&&key&&(a==0||a==1||a==3||(a==6&&(d.pwdata&1)));
  bool tick=(ctrl&2)?(sync&&!prev):(uint64_t(phase)+1==uint64_t(div)+1);
  bool expired=false;
  if(!(ctrl&4)||restart){phase=0;count=0;}
  else {
   phase=(phase==div)?0:(uint64_t(phase)+1)%PMOD;
   if(tick){uint64_t next=uint64_t(count)+1,period=cmp?cmp:MOD;expired=next==period;count=expired?0:next%MOD;}
  }
  bool ev=expired&&(ctrl&1);
  if(rd&&a==4){alarm=false;if(ev)++clear_events;}
  if(ev){alarm=true;++events;}
  if(wr){
   if(key){if(a==0)ctrl=d.pwdata&7;if(a==1)div=d.pwdata%PMOD;if(a==3)cmp=d.pwdata%MOD;if(a==6&&(d.pwdata&1))++feeds;}
   else if(a!=5)++blocked;
   key=(a==5&&d.pwdata==0x5f3759df);
  }
  if(d.psel&&d.penable&&!legal(d))++errors;
  prev=sync;sync=meta;meta=d.rtc_i;
 }
};
int main(int argc,char**argv){
 Verilated::commandArgs(argc,argv);Vecos_wdg d;Model m;uint64_t cycles=0;std::mt19937 rng(argc>1?std::stoul(argv[1]):1);
 auto fail=[&](const char*msg){throw std::runtime_error(std::string(msg)+" cycle="+std::to_string(cycles));};
 auto comb=[&](){d.eval();bool legal=m.legal(d);uint32_t expect=d.psel&&d.penable&&!d.pwrite&&legal?m.value((d.paddr>>2)&15):0;
  if(d.prdata!=expect||d.pready!=1||d.pslverr!=(d.psel&&d.penable&&!legal)||d.reset_req!=m.alarm)fail("scoreboard");};
 auto step=[&](){d.clk=0;comb();m.edge(d);d.clk=1;d.eval();++cycles;d.clk=0;comb();
  // Observe every public register between active edges without read side effects.
  auto s=d.psel,e=d.penable,w=d.pwrite;auto a=d.paddr;d.psel=d.penable=1;d.pwrite=0;
  for(unsigned r=0;r<7;r++){d.paddr=r*4;comb();}d.psel=s;d.penable=e;d.pwrite=w;d.paddr=a;comb();};
 auto idle=[&](uint64_t n){d.psel=d.penable=0;for(uint64_t i=0;i<n;i++)step();};
 auto reset=[&](){d.psel=d.penable=0;d.resetn=0;d.eval();m.edge(d);step();d.resetn=1;idle(3);};
 auto write=[&](unsigned a,uint32_t v){d.psel=1;d.penable=0;d.pwrite=1;d.paddr=a*4;d.pwdata=v;d.pstrb=15;step();d.penable=1;step();d.psel=d.penable=0;};
 auto cfg=[&](unsigned a,uint32_t v){write(5,0x5f3759df);write(a,v);};
 try{
  d.clk=0;d.rtc_i=0;d.paddr=d.pwdata=0;d.pstrb=15;d.pwrite=0;reset();
  // Zero/one/max compare and prescale, external high dwell, masked overflow.
  for(unsigned div: {0u,1u,3u,unsigned(PMOD-1)})for(unsigned cmp:{0u,1u,2u,7u,unsigned(MOD-1)}){
   cfg(0,0);cfg(1,div);cfg(3,cmp);cfg(0,5);idle(div==PMOD-1?PMOD+10:100);
   cfg(6,1);idle(50);cfg(6,0);idle(20);
  }
  cfg(0,0);cfg(1,0);cfg(3,4);cfg(0,7);d.rtc_i=1;idle(150);d.rtc_i=0;idle(10);
  for(int i=0;i<10;i++){d.rtc_i=1;idle(7);d.rtc_i=0;idle(9);}
  cfg(0,0);cfg(3,1);cfg(0,5);
  // Read-clear and timeout on the same edge: timeout must remain visible.
  d.psel=d.penable=1;d.pwrite=0;d.paddr=16;step();step();
  cfg(6,1);idle(5);
  // Cross 8/16-bit carry boundaries in both arithmetic implementations.
  cfg(0,0);cfg(1,0);cfg(3,0);cfg(0,4);idle(CW>=17?140000:MOD*3);
  for(unsigned i=0;i<240000;i++){
   if(rng()%4001==0){reset();continue;}
   d.rtc_i=(rng()%11==0)?!d.rtc_i:d.rtc_i;
   d.psel=rng()%5!=0;d.penable=rng()%4!=0;d.pwrite=rng()&1;unsigned a=rng()%9;d.paddr=a*4+(rng()%31==0?1:0);d.pstrb=rng()%23==0?1:15;
   d.pwdata=rng();if(a==5&&rng()%4)d.pwdata=0x5f3759df;if(a==1)d.pwdata=rng()%8;if(a==3)d.pwdata=rng()%16;
   step();
  }
  if(!m.events||!m.feeds||!m.blocked||!m.errors||!m.clear_events)fail("coverage");
  std::cout<<"WDG_PASS cycles="<<cycles<<" timeouts="<<m.events<<" feeds="<<m.feeds<<" blocked="<<m.blocked<<" illegal="<<m.errors<<" clear_collision="<<m.clear_events<<"\n";
 }catch(const std::exception&e){std::cerr<<"WDG_FAIL "<<e.what()<<"\n";return 1;}
}
