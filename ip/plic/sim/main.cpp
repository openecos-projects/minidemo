#include "Vecos_plic.h"
#include "verilated.h"
#include <array>
#include <random>
#include <cstdio>
#include <stdexcept>
struct Model {
 std::array<unsigned,32> pr{},q{};uint32_t en=0,pend=0,busy=0,edge=0,prev=0;unsigned limit=7,threshold=0;
 unsigned winner()const{unsigned id=0;for(unsigned i=1;i<32;++i)if((en&pend&(1u<<i)) && pr[i]>pr[id])id=i;return id;}
 uint32_t read(uint32_t a)const{if(a>=4 && a<=124 && !(a&3))return pr[a/4];switch(a){case 0:return 0;case 0x1000:return pend;case 0x2000:return en;case 0x200000:return threshold;case 0x200004:return winner();case 0x300000:return edge;case 0x300004:return limit;default:return 0;}}
 bool valid(uint32_t a,bool wr,unsigned st)const{return !(a&3)&&(!wr||st==15)&&((a<=124)||a==0x2000||a==0x200000||a==0x200004||a==0x300000||a==0x300004||(a==0x1000&&!wr));}
 void step(uint32_t inputs,bool wr,bool rd,uint32_t a,uint32_t data){
  auto old=*this;unsigned id=old.winner();
  for(unsigned i=1;i<32;++i){uint32_t b=1u<<i;bool promote=!(old.pend&b)&&!(old.busy&b)&&old.q[i];bool rise=(inputs&b)&&!(old.prev&b);
   if(!(old.edge&b))q[i]=0;else if(rise&&!promote){if(q[i]<old.limit)++q[i];}else if(!rise&&promote)--q[i];
   if(!(old.pend&b)&&!(old.busy&b)&&((old.edge&b)?old.q[i]!=0:bool(inputs&b)))pend|=b;
   if(rd&&a==0x200004&&id==i){pend&=~b;busy|=b;}
   if(wr&&a==0x200004&&data==i&&(old.en&b))busy&=~b;
  }
  prev=inputs;
  if(wr){if(a>=4&&a<=124)pr[a/4]=data&15;switch(a){case 0x2000:en=data&~1u;break;case 0x200000:threshold=data&15;break;case 0x300000:edge=data&~1u;break;case 0x300004:limit=data&7;break;}}
 }
};
int main(){try{
 Vecos_plic d;Model m;std::mt19937 r(314159);unsigned ticks=0,claims=0;uint32_t pins=0;
 auto check=[&](bool b){if(!b)throw std::runtime_error("scoreboard cycle "+std::to_string(ticks));};
 auto cycle=[&](bool sel,bool enable,bool wr,uint32_t a,uint32_t data,unsigned st,bool reset=false){
  d.clk=0;d.resetn=!reset;d.psel=sel;d.penable=enable;d.pwrite=wr;d.paddr=a;d.pwdata=data;d.pstrb=st;d.irq_i=pins;d.eval();
  if(reset)m=Model{};
  bool access=sel&&enable;bool valid=m.valid(a,wr,st);uint32_t result=d.prdata;
  check(d.pready==1 && bool(d.pslverr)==(access&&!valid));
  if(access&&valid)check(result==m.read(a));else if(!access)check(result==0);
  check(bool(d.irq_o)==(m.pr[m.winner()]>m.threshold));
  if(!reset)m.step(pins,access&&valid&&wr,access&&valid&&!wr,a,data);
  if(access&&valid&&!wr&&a==0x200004&&result)++claims;
  d.clk=1;d.eval();if(reset)m=Model{};
  check(bool(d.irq_o)==(m.pr[m.winner()]>m.threshold));++ticks;return result;
 };
 auto idle=[&](unsigned n){while(n--)cycle(false,false,false,0,0,15);};
 auto write=[&](uint32_t a,uint32_t v){cycle(1,0,1,a,v,15);cycle(1,1,1,a,v,15);idle(1);};
 auto read=[&](uint32_t a){cycle(1,0,0,a,0,15);auto v=cycle(1,1,0,a,0,15);idle(1);return v;};
 cycle(0,0,0,0,0,15,true);
 for(unsigned i=1;i<32;++i)write(i*4,1);write(0x2000,~0u);
 pins=~1u;idle(3);pins=0;idle(2);
 for(unsigned i=1;i<32;++i)check(read(0x200004)==i);
 // Complete all outstanding claims in reverse order (old core rejects this).
 for(unsigned i=31;i;--i)write(0x200004,i);
 pins=~1u;idle(3);pins=0;idle(2);for(unsigned i=1;i<32;++i){check(read(0x200004)==i);write(0x200004,i);}
 write(0x300000,2);write(0x300004,7);
 for(unsigned n=0;n<8;++n){pins=2;idle(2);pins=0;idle(2);}idle(50);
 for(unsigned n=0;n<8;++n){check(read(0x200004)==1);write(0x200004,1);idle(2);}check(read(0x200004)==0);
 const uint32_t addrs[]={0,4,8,124,0x1000,0x2000,0x200000,0x200004,0x300000,0x300004,3,128,0x200008};
 for(unsigned n=0;n<250000;++n){pins=r();uint32_t a=(r()%2)?addrs[r()%13]:(r()%32)*4;bool reset=r()%3001==0;
  uint32_t data=r();if(a==0x200004)data=r()%40;
  cycle(r()%5!=0,r()%4!=0,r()&1,a,data,r()%7?15:r()%16,reset);
 }
 std::printf("PLIC_PASS cycles=%u claims=%u\n",ticks,claims);return 0;
}catch(const std::exception&e){std::fprintf(stderr,"PLIC_FAIL %s\n",e.what());return 1;}}
