#include <stdint.h>
#include "crc_table.h"
#define UART ((volatile uint8_t *)0x10000000u)
#define FLASH ((volatile const uint32_t *)0x30000000u)
#define GPIO_IN (*(volatile const uint32_t *)0x10002004u)
#define IRAM ((volatile uint32_t *)0x80000000u)
#define DRAM ((volatile uint32_t *)0x80008000u)
#define MAGIC 0x534f4345u
#ifndef BOOT_SYS_HZ
#define BOOT_SYS_HZ 100000000u
#endif
#ifndef BOOT_UART_DIVISOR
#define BOOT_UART_DIVISOR 54u
#endif
#define RX_TIMEOUT (BOOT_SYS_HZ/20u)
union image {struct {uint32_t magic,version,text,data,bss,entry,payload_crc,header_crc;}; uint32_t words[8];};
_Static_assert(sizeof(union image)==32,"Image header size");
static inline uint32_t cycles(void){uint32_t x;__asm__ volatile("csrr %0,mcycle":"=r"(x));return x;}
static void put(uint8_t c){while(!(UART[5]&0x20)){}UART[0]=c;}
static void text(const char*s){while(*s)put((uint8_t)*s++);}
static void uart_init(void){UART[3]=0x80;UART[0]=BOOT_UART_DIVISOR&255;UART[1]=BOOT_UART_DIVISOR>>8;UART[3]=3;UART[1]=0;UART[2]=7;}
static int get(void){
    uint32_t begin=cycles();
    do{unsigned status=UART[5];if(status&0x1e)return -2;if(status&1)return UART[0];}while((uint32_t)(cycles()-begin)<RX_TIMEOUT);
    return -1;
}
// A USB/serial adapter may already hold the rest of a rejected image.
// Keep discarding bytes (including embedded magic) until one full quiet
// interval. A line error must also restart that interval and clear the FIFO.
static void drain_rejected_image(void){
    UART[2]=3;
    for(;;){
        int c=get();
        if(c==-1)return;
        if(c<0)UART[2]=3;
    }
}
static uint32_t crc_word(uint32_t crc,uint32_t word){
    for(unsigned i=0;i<4;i++){crc=(crc>>8)^crc_table[(crc^word)&255];word>>=8;}return crc;
}
static int header_valid(const union image*h){
    uint32_t crc=0xffffffffu;const uint32_t*p=h->words;
    for(unsigned i=0;i<7;i++)crc=crc_word(crc,p[i]);
    if(h->magic!=MAGIC||h->version!=1||h->header_crc!=(crc^0xffffffffu))return 0;
    if(h->text<4||h->text>32768||h->data>28672||h->bss>28672)return 0;
    if((h->text|h->data|h->bss)&3)return 0;
    if(h->data+h->bss>28672||h->entry>=h->text||(h->entry&1))return 0;
    return 1;
}
static int receive_word(uint32_t*p){
    uint32_t value=0;for(unsigned i=0;i<4;i++){int c=get();if(c<0)return 0;value|=(uint32_t)c<<(8*i);}*p=value;return 1;
}
static int load(const union image*h,int uart){
    uint32_t crc=0xffffffffu;
    for(unsigned i=0;i<(h->text+h->data)/4;i++){
        uint32_t word;if(uart){if(!receive_word(&word))return 0;}else word=FLASH[8+i];
        if(i<h->text/4)IRAM[i]=word;else DRAM[i-h->text/4]=word;
        crc=crc_word(crc,word);
    }
    if((crc^0xffffffffu)!=h->payload_crc)return 0;
    for(unsigned i=h->data/4;i<(h->data+h->bss)/4;i++)DRAM[i]=0;
    return 1;
}
static __attribute__((noreturn)) void enter(const union image*h,int uart){
    if(uart){text("OK\n");while(!(UART[5]&0x40)){}}
    __asm__ volatile("fence.i":::"memory");
    ((void(*)(void))(0x80000000u+h->entry))();
    for(;;){}
}
__attribute__((noreturn)) void boot_recovery(void){
    uart_init();text("ECOS ROM UART\n");
    for(;;){
        text("READY\n");unsigned matched=0;const char sync[]="ECOS";
        int valid=1;
        while(matched<4){
            int c=get();
            if(c<0){if(c==-1 && matched==0)continue;valid=0;break;}
            if(c==sync[matched])matched++;
            else if(matched){valid=0;break;}
        }
        union image h;uint32_t*p=h.words;h.magic=MAGIC;
        for(unsigned i=1;valid && i<8;i++)if(!receive_word(&p[i])){valid=0;break;}
        if(valid&&header_valid(&h)&&load(&h,1))enter(&h,1);
        text("ERR\n");drain_rejected_image();
    }
}
// Keep the GPIO load on the same fetch boundary across recovery code changes.
__attribute__((aligned(4))) void boot_main(void){
    // GPIO0 is sampled only at startup; a high strap requests UART recovery.
    if(GPIO_IN&1)boot_recovery();
    union image h;uint32_t*p=h.words;
    for(unsigned i=0;i<8;i++)p[i]=FLASH[i];
    if(header_valid(&h)&&load(&h,0))enter(&h,0);
    boot_recovery();
}
