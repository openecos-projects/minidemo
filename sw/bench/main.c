#include <stdint.h>
#define UART ((volatile uint8_t *)0x10000000u)
#define MSIP (*(volatile uint32_t *)0x02000010u)
static volatile uint32_t data[2048], irq_seen, irq_begin, irq_latency;
static inline uint32_t cycle(void){uint32_t x;__asm__ volatile("csrr %0,mcycle":"=r"(x)::"memory");return x;}
static inline uint32_t retired(void){uint32_t x;__asm__ volatile("csrr %0,minstret":"=r"(x)::"memory");return x;}
static void put(char c){while(!(UART[5]&0x20)){}UART[0]=(uint8_t)c;}
static void text(const char*s){while(*s)put(*s++);}
static void hex(uint32_t v){for(int n=7;n>=0;n--){unsigned x=(v>>(4*n))&15;put(x<10?'0'+x:'a'+x-10);}}
static void report(const char* name,uint32_t cycles,uint32_t instructions,uint32_t value){text("BENCH ");text(name);put(' ');hex(cycles);put(' ');hex(instructions);put(' ');hex(value);put('\n');}
__attribute__((noinline,noclone)) static uint32_t alu(unsigned n){uint32_t x=1;while(n--){x^=x<<13;x^=x>>17;x^=x<<5;}return x;}
__attribute__((noinline,noclone,section(".flashbench"))) static uint32_t flash_alu(unsigned n){uint32_t x=1;while(n--){x^=x<<13;x^=x>>17;x^=x<<5;}return x;}
__attribute__((noinline,noclone)) static uint32_t branches(unsigned n){uint32_t x=0;for(unsigned i=0;i<n;i++){uint32_t v=data[i&2047];if(v&1)x+=v;else x^=v;}return x;}
__attribute__((noinline,noclone)) static uint32_t memory(unsigned n){uint32_t x=0;for(unsigned i=0;i<n;i++){unsigned p=(i*509)&2047;data[p]+=i;x^=data[p];}return x;}
__attribute__((noinline,noclone)) static uint32_t multiply(unsigned n){uint32_t x=1;for(unsigned i=0;i<n;i++){uint32_t b=i|3;__asm__ volatile("mul %0,%0,%1":"+r"(x):"r"(b));x+=i;}return x;}
__attribute__((noinline,noclone)) static uint32_t divide(unsigned n){uint32_t x=0;for(unsigned i=0;i<n;i++){uint32_t a=0xdeadbeefu^(i*0x10203u),b=(i&15)+3,q;__asm__ volatile("divu %0,%1,%2":"=r"(q):"r"(a),"r"(b));x+=q;}return x;}
__attribute__((noinline,noclone)) static uint32_t flash_data(unsigned n){volatile const uint32_t*p=(const uint32_t*)0x30010000u;uint32_t x=0;for(unsigned i=0;i<n;i++)x+=p[i];return x;}
static void measure(const char* name,uint32_t(*fn)(unsigned),unsigned n){uint32_t c=cycle(),r=retired();uint32_t value=fn(n);r=retired()-r;c=cycle()-c;report(name,c,r,value);}
void trap_handler(uint32_t cause){if(cause!=0x80000003u){text("BENCH FAIL trap\n");for(;;){}}irq_latency=cycle()-irq_begin;MSIP=0;irq_seen=1;}
int main(void){
    UART[3]=0x80;UART[0]=54;UART[1]=0;UART[3]=3;UART[2]=7;
    text("BENCH BEGIN\n");for(unsigned i=0;i<2048;i++)data[i]=i*17+3;
    measure("sram_alu",alu,256);measure("flash_alu",flash_alu,256);
    measure("branch",branches,1024);measure("memory",memory,1024);
    measure("multiply",multiply,256);measure("divide",divide,256);
    measure("flash_data",flash_data,256);
    __asm__ volatile("csrs mie,%0"::"r"(8));__asm__ volatile("csrs mstatus,%0"::"r"(8));
    irq_begin=cycle();MSIP=1;while(!irq_seen){}__asm__ volatile("csrc mstatus,%0"::"r"(8));
    report("software_irq",irq_latency,0,irq_seen);text("BENCH PASS\n");while(!(UART[5]&0x40)){}for(;;){}
}
