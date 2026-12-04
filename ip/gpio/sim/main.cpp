#include "Vecos_gpio.h"
#include "verilated.h"
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <random>
#ifndef GPIO_WIDTH
#define GPIO_WIDTH 32
#endif
#ifndef GPIO_RESET
#define GPIO_RESET 0xffffffffu
#endif
constexpr uint32_t mask=uint32_t((uint64_t(1)<<GPIO_WIDTH)-1);
struct Model {
 uint32_t dir=0,out=0,en=0,t0=0,t1=0,pending=0,iof=GPIO_RESET&mask,mux=0,m=0,s=0,q=0;
 uint32_t read(unsigned a)const {
  switch(a){case 0:return dir;case 1:return q;case 2:return out;case 3:return en;
   case 4:return t0;case 5:return t1;case 6:case 9:return pending;case 7:return iof;case 8:return mux;default:return 0;}
 }
 void step(Vecos_gpio&d){
  if(!d.resetn){*this=Model{};return;}
  uint32_t events=0;
  for(unsigned k=0;k<GPIO_WIDTH;k++)if((en>>k)&1){
   bool before=(q>>k)&1,now=(s>>k)&1,v=false;
   switch((((t1>>k)&1)<<1)|((t0>>k)&1)){
    case 0:v=before;break;case 1:v=!before;break;case 2:v=!before&&now;break;case 3:v=before&&!now;break;}
   if(v)events|=uint32_t(1)<<k;
  }
  q=s;s=m;m=d.gpio_i&mask;
  unsigned a=(d.paddr>>2)&15;bool access=d.psel&&d.penable;
  if(access&&!d.pwrite&&a==6)pending=0;
  if(access&&d.pwrite&&a==9)pending&=~d.pwdata;
  pending|=events;
  if(access&&d.pwrite){uint32_t v=d.pwdata&mask;
   switch(a){case 0:dir=v;break;case 2:out=v;break;case 3:en=v;break;case 4:t0=v;break;
    case 5:t1=v;break;case 7:iof=v;break;case 8:mux=v;break;
    case 10:out|=v;break;case 11:out&=~v;break;case 12:out^=v;break;}
  }
 }
};
int main(int argc,char**argv){
 Verilated::commandArgs(argc,argv);Vecos_gpio d;Model m;uint64_t cycles=0,checks=0;std::mt19937 r(0x6015);
 auto check=[&](){
  uint32_t data=d.psel&&d.penable&&!d.pwrite?m.read((d.paddr>>2)&15):0;
  uint32_t out=0,oe=0;
  for(unsigned k=0;k<GPIO_WIDTH;k++){
   uint32_t bit=uint32_t(1)<<k;bool alt=m.iof&bit,one=m.mux&bit;
   out|=(alt?(one?d.alt1_o:d.alt0_o):m.out)&bit;
   oe|=(alt?(one?d.alt1_oe:d.alt0_oe):m.dir)&bit;
  }
  if(d.prdata!=data||!d.pready||d.pslverr||d.irq_o!=bool(m.pending)||d.gpio_o!=out||d.gpio_oe!=oe||d.alt_i!=(d.gpio_i&m.iof))
   throw std::runtime_error("scoreboard cycle "+std::to_string(cycles));
  ++checks;
 };
 auto tick=[&](){d.clk=0;d.eval();if(d.resetn)check();m.step(d);d.clk=1;d.eval();check();d.clk=0;d.eval();++cycles;};
 auto idle=[&](unsigned n){d.psel=0;for(unsigned i=0;i<n;i++)tick();};
 auto wr=[&](unsigned a,uint32_t v){d.psel=1;d.penable=0;d.pwrite=1;d.paddr=a;d.pwdata=v;d.pstrb=15;tick();d.penable=1;tick();d.psel=0;};
 auto rd=[&](unsigned a){d.psel=1;d.penable=0;d.pwrite=0;d.paddr=a;tick();d.penable=1;d.eval();uint32_t v=d.prdata;tick();d.psel=0;return v;};
 try{
  d.resetn=0;tick();d.resetn=1;idle(3);
  // Sequential independent rising edges must accumulate while IRQ is already high.
  wr(0x14,mask);wr(0x0c,mask);d.gpio_i=1;idle(6);
  if(GPIO_WIDTH>1){d.gpio_i=3;idle(6);if(rd(0x24)!=3)throw std::runtime_error("independent pending");}
  // Match a rising event to the exact APB read-clear edge.
  wr(0x14,mask);wr(0x10,0);wr(0x0c,mask);d.gpio_i=0;idle(6);wr(0x24,mask);
  d.gpio_i=1;tick();d.psel=1;d.penable=0;d.pwrite=0;d.paddr=0x18;tick();
  d.penable=1;tick();d.psel=0;
  if(rd(0x24)!=1)throw std::runtime_error("same-cycle event/clear collision");
  wr(0x0c,0);wr(0x24,mask);
  for(unsigned k=0;k<GPIO_WIDTH;k++)for(unsigned mode=0;mode<4;mode++){
   uint32_t bit=uint32_t(1)<<k;wr(0x10,mode&1?bit:0);wr(0x14,mode&2?bit:0);wr(0x0c,bit);
   d.gpio_i=0;idle(5);(void)rd(0x18);d.gpio_i=bit;idle(5);(void)rd(0x18);
   d.gpio_i=0;idle(5);(void)rd(0x18);wr(0x0c,0);wr(0x24,mask);
   for(unsigned alt=0;alt<3;alt++){wr(0x1c,alt?bit:0);wr(0x20,alt==2?bit:0);wr(0,bit);wr(8,bit);
    d.alt0_o=~bit&mask;d.alt1_o=bit;d.alt0_oe=bit;d.alt1_oe=0;idle(2);}
  }
  for(unsigned i=0;i<300000;i++){
   d.resetn=(r()%1024)!=0;d.gpio_i=r()&mask;d.alt0_o=r()&mask;d.alt1_o=r()&mask;
   d.alt0_oe=r()&mask;d.alt1_oe=r()&mask;d.psel=r()&1;d.penable=r()&1;d.pwrite=r()&1;
   d.paddr=r();d.pwdata=r();d.pstrb=r()&15;tick();
  }
  std::cout<<"GPIO_PASS width="<<GPIO_WIDTH<<" cycles="<<cycles<<" checks="<<checks<<"\n";
 }catch(const std::exception&e){std::cerr<<"GPIO_FAIL "<<e.what()<<"\n";return 1;}
}
