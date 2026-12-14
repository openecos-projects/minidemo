#include <stdint.h>
#include "muldiv_vectors.h"

#ifndef UART_DLL
#define UART_DLL 54
#endif
#define UART ((volatile uint8_t *)0x10000000u)
#define WDG ((volatile uint32_t *)0x10005000u)
#define RESET_CTRL ((volatile uint32_t *)0x10006000u)
#define PWM ((volatile uint32_t *)0x10004000u)
#define GPTIMER ((volatile uint32_t *)0x10003000u)
#define GPIO ((volatile uint32_t *)0x10002000u)
#define PLIC ((volatile uint32_t *)0x0c000000u)
#define I2C ((volatile uint32_t *)0x10001000u)
#define TIMER ((volatile uint32_t *)0x02000000u)
static volatile uint32_t timer_count,software_count,rx_count,i2c_count,i2c_status,gpio_count,gpio_status;
static volatile uint32_t gptimer_count,gptimer_status,pwm_count,pwm_status;
static volatile uint8_t rx_byte;
static volatile uint32_t initialized=0x12345678;
static uint32_t buffer[2048];

static void putchar_uart(uint8_t ch) {
    while(!(UART[5]&0x20)) {}
    UART[0]=ch;
}
static void puts_uart(const char *text) {while(*text)putchar_uart((uint8_t)*text++);}
static void fail(void) {puts_uart("FAIL\n");for(;;){} }

static void check_muldiv(void) {
    for(unsigned i=0;i<sizeof(m_vectors)/sizeof(m_vectors[0]);++i) {
        uint32_t a=m_vectors[i][0],b=m_vectors[i][1],actual[8];
        // Inline assembly keeps all eight instructions, including divide by
        // zero and signed overflow whose C-language behavior is unsuitable.
#define M_OP(index,insn) __asm__ volatile(insn " %0,%1,%2":"=r"(actual[index]):"r"(a),"r"(b))
        M_OP(0,"mul");M_OP(1,"mulh");M_OP(2,"mulhsu");M_OP(3,"mulhu");
        M_OP(4,"div");M_OP(5,"divu");M_OP(6,"rem");M_OP(7,"remu");
#undef M_OP
        for(unsigned op=0;op<8;++op)if(actual[op]!=m_vectors[i][2+op])fail();
    }
}

void trap_handler(uint32_t cause) {
    if(cause==0x80000007u) {TIMER[2]=0xffffffff;TIMER[3]=0xffffffff;++timer_count;}
    else if(cause==0x80000003u) {TIMER[4]=0;++software_count;}
    else if(cause==0x8000000bu) {
        unsigned id;
        while((id=PLIC[0x200004/4])!=0) {
            if(id==2) {i2c_status=I2C[5];I2C[4]=1;++i2c_count;}
            else if(id==5) {pwm_status=PWM[8];PLIC[0x2000/4]&=~32u;++pwm_count;}
            else if(id==4) {GPTIMER[0]=0;gptimer_status=GPTIMER[4];++gptimer_count;}
            else if(id==3) {gpio_status=GPIO[6];++gpio_count;}
            else if(id==1) {while(UART[5]&1) {rx_byte=UART[0];++rx_count;}}
            else fail();
            PLIC[0x200004/4]=id;
        }
    } else fail();
}

static uint32_t i2c_command(unsigned command) {
    // Mask machine IRQ during publication to avoid a completion/read race.
    __asm__ volatile("csrc mstatus,%0"::"r"(8):"memory");
    i2c_count=0;I2C[4]=command;
    __asm__ volatile("csrs mstatus,%0"::"r"(8):"memory");
    unsigned timeout=1000000;
    while(!i2c_count && --timeout) {}
    if(!timeout || (i2c_status&0x20))fail();
    return i2c_status;
}
static void i2c_send(unsigned byte,unsigned flags) {
    I2C[2]=byte;
    if(i2c_command(0x10|flags)&0x80)fail();
}
static void check_i2c(void) {
    I2C[0]=0;I2C[1]=124;I2C[0]=0xc0;
    i2c_send(0xa0,0x80);i2c_send(0x40,0);
    for(unsigned i=0;i<16;++i)i2c_send((i*17+3)&255,i==15?0x40:0);
    i2c_send(0xa0,0x80);i2c_send(0x40,0);i2c_send(0xa1,0x80);
    for(unsigned i=0;i<16;++i) {
        i2c_command(0x20|(i==15?0x48:0));
        if(I2C[3]!=((i*17+3)&255))fail();
    }
    I2C[0]=0;I2C[4]=1;
    puts_uart("I2C read/write and IRQ PASS\n");
}

static void gpio_settle(void) {for(volatile unsigned n=0;n<200;++n){} }
static void check_gpio(void) {
    GPIO[3]=0;GPIO[7]=0;GPIO[2]=0;GPIO[0]=15;gpio_settle();
    GPIO[10]=5;gpio_settle();if(GPIO[1]!=0xa5)fail();
    GPIO[11]=1;GPIO[12]=3;gpio_settle();if(GPIO[1]!=0xa7)fail();
    GPIO[11]=1;gpio_settle();GPIO[4]=0;GPIO[5]=1;GPIO[9]=255;GPIO[3]=1;
    GPIO[10]=1;unsigned timeout=1000000;while(!gpio_count && --timeout){}
    if(!timeout || gpio_count!=1 || gpio_status!=1)fail();
    GPIO[3]=0;GPIO[9]=255;
    GPIO[8]=1;GPIO[7]=1;gpio_settle();if(GPIO[1]&1)fail();
    GPIO[7]=0;gpio_settle();puts_uart("GPIO and IRQ PASS\n");
    while(!(UART[5]&0x40)){}
    GPIO[8]=0;GPIO[7]=1;gpio_settle();puts_uart("GPIO PINMUX PASS\n");
    while(!(UART[5]&0x40)){}gpio_settle();if(!(GPIO[1]&1))fail();
}

static void check_gptimer(void) {
    GPTIMER[0]=0;GPTIMER[1]=9;GPTIMER[3]=99;GPTIMER[6]=1;GPTIMER[0]=13;
    unsigned timeout=1000000;while(!gptimer_count && --timeout){}
    if(!timeout || gptimer_status!=1)fail();
    GPIO[7]|=0xc0;GPTIMER[9]=1;
    puts_uart("Timer capture ready\n");
    timeout=1000000;while((GPTIMER[10]&3)!=3 && --timeout){}
    if(!timeout || GPTIMER[7]!=64 || GPTIMER[8]!=24)fail();
    GPTIMER[9]=0;GPTIMER[10]=3;
    gptimer_count=0;GPTIMER[3]=3;GPTIMER[0]=15;
    timeout=1000000;while(!gptimer_count && --timeout){}
    if(!timeout || gptimer_status!=1)fail();
    puts_uart("APB Timer and capture PASS\n");
}

static void check_pwm(void) {
    PWM[0]=4;PWM[1]=2;PWM[3]=40;PWM[4]=10;PWM[5]=20;PWM[6]=0;PWM[7]=40;PWM[9]=1;
    GPIO[8]|=0x1e;GPIO[7]|=0x9e;PWM[0]=3;
    unsigned timeout=1000000;while(!pwm_count && --timeout){}
    if(!timeout || pwm_status!=1)fail();
    GPTIMER[9]=0;GPTIMER[10]=3;
    puts_uart("PWM capture ready\n");
    while(!(UART[5]&0x40)){}
    GPTIMER[9]=1;timeout=1000000;while((GPTIMER[10]&3)!=3 && --timeout){}
    if(!timeout || GPTIMER[7]!=120 || GPTIMER[8]!=90)fail();
    GPTIMER[9]=0;GPTIMER[10]=3;
    puts_uart("PWM capture loopback PASS\n");
}

static uint32_t crc32(const uint8_t *data,unsigned count) {
    uint32_t crc=0xffffffff;
    for(unsigned i=0;i<count;++i) {
        crc^=data[i];
        for(unsigned b=0;b<8;++b)crc=(crc>>1)^(0xedb88320u&(0u-(crc&1u)));
    }
    return ~crc;
}

static void wdg_write(unsigned index,uint32_t value) {WDG[5]=0x5f3759df;WDG[index]=value;}
static void check_reset_sequence(void) {
    uint32_t cause=RESET_CTRL[0];
    if(RESET_CTRL[2]!=0x52535401)fail();
    if(cause==1) {
        wdg_write(1,31);wdg_write(3,4096);wdg_write(0,5);
        for(unsigned i=0;i<16;++i) {
            for(volatile unsigned wait=0;wait<128;++wait){}
            wdg_write(6,1);
            if(WDG[4])fail();
        }
        wdg_write(0,0);
        puts_uart("WDG feed PASS\nWDG timeout armed\n");while(!(UART[5]&0x40)){}
        wdg_write(1,0);wdg_write(3,128);wdg_write(0,5);
        for(;;){}
    } else if(cause==3) {
        puts_uart("WDG reboot PASS\nSoftware reset armed\n");while(!(UART[5]&0x40)){}
        RESET_CTRL[1]=0x52535421;for(;;){}
    } else if(cause==7) {
        RESET_CTRL[0]=7;if(RESET_CTRL[0])fail();
        puts_uart("Software reboot PASS\n");
    } else fail();
}

int main(void) {
    UART[3]=0x80;UART[0]=UART_DLL;UART[1]=0;UART[3]=3;UART[2]=7;
    check_reset_sequence();
    puts_uart("hello ecos rv32\n");
    if(initialized!=0x12345678 || timer_count || software_count || rx_count)fail();
    for(unsigned i=0;i<2048;++i)buffer[i]=i^0xa5a55a5a;
    for(unsigned i=0;i<2048;++i)if(buffer[i]!=(i^0xa5a55a5a))fail();
    // Exercise every byte lane and halfword lane through the actual SRAM bus.
    volatile uint8_t *bytes=(volatile uint8_t *)buffer;
    for(unsigned i=0;i<8192;++i)bytes[i]=(uint8_t)(i^(i>>8));
    for(unsigned i=0;i<8192;++i)if(bytes[i]!=(uint8_t)(i^(i>>8)))fail();
    if(crc32((const uint8_t *)"123456789",9)!=0xcbf43926)fail();
    puts_uart("SRAM and C PASS\n");
    check_muldiv();
    puts_uart("RV32IMC PASS\n");
    // Flash remains available as data after the executable image was copied.
    if(*(volatile uint32_t *)0x30000000u!=0x534f4345u)fail();
    puts_uart("Flash PASS\n");
    __asm__ volatile("csrw mie,%0\ncsrs mstatus,%1"::"r"(0x888),"r"(8):"memory");
    TIMER[4]=1;
    while(!software_count){}
    uint32_t now=TIMER[0];TIMER[3]=0;TIMER[2]=now+2000;
    while(!timer_count){}
    if(software_count!=1 || timer_count!=1)fail();
    puts_uart("Timer and software IRQ PASS\n");
    PLIC[1]=1;PLIC[2]=2;PLIC[3]=3;PLIC[4]=4;PLIC[5]=5;PLIC[0x2000/4]=62;
    check_i2c();
    check_gpio();
    check_gptimer();
    check_pwm();
    UART[1]=1;
    puts_uart("UART IRQ ready: q to quit\n");
    for(;;) {
        if(rx_count) {
            uint8_t ch=rx_byte;rx_count=0;
            if(ch=='q' || ch=='Q')break;
            putchar_uart(ch);
        }
    }
    UART[1]=0;
    puts_uart("UART IRQ PASS\nbye ecos\n");
    while(!(UART[5]&0x40)){}
    return 0;
}
