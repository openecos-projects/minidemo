#include "Vecos_timer.h"
#include "verilated.h"
#include <cstdint>
#include <random>
#include <iostream>
#include <stdexcept>
#ifndef CW
#define CW 32
#endif
#ifndef PW
#define PW 20
#endif
static constexpr uint32_t cm=uint32_t((uint64_t(1)<<CW)-1),pm=uint32_t((uint64_t(1)<<PW)-1);
struct Model {
 uint32_t control=0,div=0,phase=0,reload=0,count=0,capture=0,time=0,last=0,period=0,high=0,cc=0,cs=0;
 bool irq=false,stopped=false,previous_enable=false,seen=false,em=false,es=false,ep=false,im=false,is=false,ip=false;
 uint32_t read(unsigned a)const {switch(a){case 0:return control;case 1:return div;case 2:return capture;case 3:return reload;case 4:case 6:return irq;case 5:return count;case 7:return period;case 8:return high;case 9:return cc;case 10:return cs;default:return 0;}}
 void step(const Vecos_timer&d){
  if(!d.resetn){*this=Model{};return;}
  bool w=d.psel&&d.penable&&d.pwrite,r=d.psel&&d.penable&&!d.pwrite;
  unsigned a=(d.paddr>>2)&15,mode=(control>>4)&7;
  bool on=control&4,down=control&8,external=control&2;
  bool er=es&&!ep,cr=is&&!ip,cf=!is&&ip;
  bool hit=on&&previous_enable&&(external?er:phase==div);
  bool terminal=down?count==0:count==cm;
  bool event=hit&&terminal&&(control&1);
  if((r&&a==4)||(w&&a==6&&(d.pwdata&1)))irq=false;
  if(event)irq=true;
  if(!on)count=0;else if(!previous_enable)count=reload;else if(hit)count=terminal?reload:((down?count-1:count+1)&cm);
  if(!on||!previous_enable||(w&&a==1)||phase==div)phase=0;else phase=(phase+1)&pm;
  previous_enable=on;
  if(mode==3){capture=0;stopped=false;}
  else if(mode==4){capture=cm;stopped=false;}
  else if((control&128)&&!stopped){if((mode==1&&cr)||(mode==2&&cf))stopped=true;else capture=(capture-1)&cm;}
  unsigned events=0;
  if(!(cc&1))seen=false;
  else {
   if(cf&&seen){high=(time-last)&cm;events|=2;}
   if(cr){if(seen){period=(time-last)&cm;events|=1;}last=time;seen=true;}
  }
  if(w&&a==10)cs&=~d.pwdata;
  cs|=events;
  time=(time+1)&cm;
  ep=es;es=em;em=d.exclk_i;ip=is;is=im;im=d.cap_i;
  if(w)switch(a){case 0:control=d.pwdata&255;break;case 1:div=d.pwdata&pm;break;case 3:reload=d.pwdata&cm;break;case 9:cc=d.pwdata&3;break;}
 }
};
int main(int argc,char**argv){
 Verilated::commandArgs(argc,argv);Vecos_timer d;Model m;uint64_t cycles=0,checks=0;std::mt19937 rng(argc>1?std::stoul(argv[1]):240612);
 auto check=[&](){uint32_t expected=d.psel&&d.penable&&!d.pwrite?m.read((d.paddr>>2)&15):0;
  if(d.prdata!=expected||!d.pready||d.pslverr||bool(d.irq_o)!=(m.irq||((m.cc&2)&&m.cs)))throw std::runtime_error("scoreboard cycle="+std::to_string(cycles)+" address="+std::to_string(d.paddr)+" expected="+std::to_string(expected)+" actual="+std::to_string(d.prdata));++checks;};
 auto tick=[&](){d.clk=0;d.eval();if(d.resetn)check();m.step(d);d.clk=1;d.eval();check();d.clk=0;d.eval();cycles++;};
 auto idle=[&](unsigned n){d.psel=0;while(n--)tick();};
 auto wr=[&](unsigned a,uint32_t v){d.psel=1;d.penable=0;d.pwrite=1;d.paddr=a;d.pwdata=v;d.pstrb=15;tick();d.penable=1;tick();d.psel=0;};
 auto rd=[&](unsigned a){d.psel=1;d.penable=0;d.pwrite=0;d.paddr=a;tick();d.penable=1;d.eval();check();uint32_t v=d.prdata;tick();d.psel=0;return v;};
 try {
 d.resetn=0;tick();d.resetn=1;idle(4);
 // One external rising edge must produce one tick irrespective of high time.
 wr(12,0);wr(0,15);idle(8);d.exclk_i=1;idle(8);if(rd(16)!=1)throw std::runtime_error("external first edge");idle(20);if(rd(16)!=0)throw std::runtime_error("external repeated level");
 d.exclk_i=0;idle(5);d.exclk_i=1;idle(5);if(rd(16)!=1)throw std::runtime_error("external second edge");
 // Terminal-count and read-clear collision: period one cannot be cleared away.
 wr(0,0);wr(4,0);wr(12,0);wr(0,13);idle(8);(void)rd(16);if(rd(24)!=1)throw std::runtime_error("event clear collision");wr(0,0);(void)rd(16);
 // Up/down reload endpoints and prescaler changes, including zero and maximum.
 for(bool down:{false,true})for(uint32_t load:{0u,1u,7u,cm-1,cm})for(uint32_t div:{0u,1u,2u,7u,pm}){
  wr(0,0);wr(4,div);wr(12,load);wr(0,down?13:5);idle(100);(void)rd(20);(void)rd(16);wr(4,0);idle(20);
 }
 wr(0,0);(void)rd(16);
 // A full prescaler range including maximum, rather than only short waits.
 wr(4,pm);wr(12,1);wr(0,13);idle(pm+5);(void)rd(20);idle(pm+5);(void)rd(16);
 wr(0,0);(void)rd(16);
 // Exact period and duty measurement; synchronized edges have equal latency.
 wr(36,3);d.cap_i=0;idle(6);d.cap_i=1;idle(8);d.cap_i=0;idle(12);d.cap_i=1;idle(5);
 if(rd(28)!=(20u&cm)||rd(32)!=(8u&cm))throw std::runtime_error("pulse measurement");
 wr(40,3);wr(36,0);idle(4);
 for(unsigned mode:{1u,2u}){wr(0,0x30);idle(2);wr(0,0x40);idle(2);wr(0,128|(mode<<4));idle(10);d.cap_i=!d.cap_i;idle(5);(void)rd(8);}
 for(unsigned i=0;i<500000;i++){
  if(i%1024==0){wr(0,0);wr(4,rng()%8);wr(12,(rng()&1)?rng()%16:cm-rng()%16);wr(0,rng()&255);wr(36,rng()&3);}
  d.resetn=rng()%8192!=0;d.exclk_i=(rng()%4)?d.exclk_i:!d.exclk_i;d.cap_i=(rng()%4)?d.cap_i:!d.cap_i;
  d.psel=(rng()%4)==0;d.penable=rng()&1;d.pwrite=(rng()%4)==0;d.paddr=(rng()%16)*4;d.pwdata=rng();d.pstrb=rng()&15;tick();
 }
 // Async assertion between clocks.
 d.clk=0;d.resetn=0;d.eval();m=Model{};check();tick();
 std::cout<<"TIMER_PASS cycles="<<cycles<<" checks="<<checks<<" cw="<<CW<<" pw="<<PW<<"\n";
 }catch(const std::exception&e){std::cerr<<"TIMER_FAIL "<<e.what()<<"\n";return 1;}
}
