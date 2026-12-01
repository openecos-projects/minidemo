#include "spi_flash_ip.h"
const struct sf_device sf_n25q128={256,4096,3,0x03,0x02,0x20};
static uint32_t rd(struct sf_ip *s,unsigned off){return SF_MMIO_READ(s->csr+off/4);}
static void wr(struct sf_ip *s,unsigned off,uint32_t v){SF_MMIO_WRITE(s->csr+off/4,v);}
static int wait_slot(struct sf_ip *s,int allow_held){
    for(uint32_t n=0;n<s->poll_limit;n++){
        uint32_t v=rd(s,4);
        if(!(v&1) && (!(v&2) || (allow_held && (v&16))))return SF_OK;
    }
    return SF_TIMEOUT;
}
int sf_init(struct sf_ip *s,uintptr_t base,uint32_t limit){
    if(!s || (base&3) || !limit)return SF_ARGUMENT;
    s->csr=(volatile uint32_t *)base;s->poll_limit=limit;s->mode=0;
    if(rd(s,0)!=0x53460200)return SF_DEVICE;
    return wait_slot(s,0);
}
int sf_configure(struct sf_ip *s,unsigned md,unsigned cd,unsigned gap,unsigned chip,
                 unsigned op,unsigned ab,unsigned dummy,int stream){
    if(!s || md>255 || cd>255 || gap<5 || gap>255 || chip>7 || op>255 ||
       (ab!=3 && ab!=4) || dummy>255)return SF_ARGUMENT;
    if(chip>=(rd(s,28)&255))return SF_ARGUMENT;
    int e=wait_slot(s,0);if(e)return e;
    wr(s,4,8);
    wr(s,8,1u|((ab==4)?2u:0u)|(stream?4u:0u)|(op<<8)|(dummy<<16));
    if((e=wait_slot(s,0)))return e;
    wr(s,12,md|(cd<<8)|(gap<<16));
    if((e=wait_slot(s,0)))return e;
    wr(s,16,chip|(chip<<8));
    if((e=wait_slot(s,0)))return e;
    return (rd(s,4)&8)?SF_DEVICE:SF_OK;
}
int sf_transfer(struct sf_ip *s,const uint8_t *tx,uint8_t *rx,size_t bytes,int keep){
    if(!s || !bytes || s->mode>3)return SF_ARGUMENT;
    while(bytes){
        size_t n=bytes>16?16:bytes;
        uint32_t words[4]={0,0,0,0};
        int e=wait_slot(s,1);if(e)return e;
        for(size_t i=0;i<n;i++){
            unsigned shift=(unsigned)(n-1-i)*8;
            words[shift/32]|=(uint32_t)(tx?tx[i]:0xff)<<(shift%32);
        }
        wr(s,4,12);
        for(unsigned i=0;i<4;i++)wr(s,32+4*i,words[i]);
        wr(s,20,(uint32_t)n*8|((uint32_t)s->mode<<8)|((bytes>n||keep)?0x800:0)|0x00020000);
        wr(s,24,1);
        uint32_t status=0;
        for(uint32_t i=0;i<s->poll_limit;i++){
            status=rd(s,4);if(status&12)break;
        }
        if(status&8)return SF_DEVICE;
        if(!(status&4))return SF_TIMEOUT;
        if(rx){
            for(unsigned i=0;i<4;i++)words[i]=rd(s,48+4*i);
            for(size_t i=0;i<n;i++){
                unsigned shift=(unsigned)(n-1-i)*8;
                rx[i]=(uint8_t)(words[shift/32]>>(shift%32));
            }
            rx+=n;
        }
        if(tx)tx+=n;
        bytes-=n;
    }
    return keep?SF_OK:wait_slot(s,0);
}
int sf_release(struct sf_ip *s){
    if(!s)return SF_ARGUMENT;
    int e=wait_slot(s,1);if(e)return e;
    if(rd(s,4)&16)wr(s,24,2);
    return wait_slot(s,0);
}
int sf_read_id(struct sf_ip *s,uint8_t id[3]){
    if(!id)return SF_ARGUMENT;
    uint8_t tx[4]={0x9f,0,0,0},rx[4];int e=sf_transfer(s,tx,rx,4,0);
    if(!e)for(unsigned i=0;i<3;i++)id[i]=rx[i+1];
    return e;
}
int sf_read_status(struct sf_ip *s,uint8_t *status){
    if(!status)return SF_ARGUMENT;
    uint8_t tx[2]={0x05,0},rx[2];int e=sf_transfer(s,tx,rx,2,0);
    if(!e)*status=rx[1];
    return e;
}
int sf_wait_ready(struct sf_ip *s){
    if(!s)return SF_ARGUMENT;
    for(uint32_t i=0;i<s->poll_limit;i++){
        uint8_t status;int e=sf_read_status(s,&status);if(e)return e;
        if(!(status&1))return SF_OK;
    }
    return SF_TIMEOUT;
}
static int write_enable(struct sf_ip *s){
    uint8_t op=0x06,status;int e=sf_transfer(s,&op,0,1,0);if(e)return e;
    e=sf_read_status(s,&status);if(e)return e;
    return (status&2)?SF_OK:SF_DEVICE;
}
static int valid_range(const struct sf_device *d,uint32_t a,size_t n){
    if(!d || (d->address_bytes!=3 && d->address_bytes!=4))return 0;
    uint64_t limit=d->address_bytes==3?0x1000000ull:0x100000000ull;
    return (uint64_t)a<limit && n<=limit-(uint64_t)a;
}
static int header(struct sf_ip *s,const struct sf_device *d,uint8_t op,uint32_t a,int keep){
    uint8_t b[5];b[0]=op;
    for(unsigned i=0;i<d->address_bytes;i++)b[1+i]=(uint8_t)(a>>(8*(d->address_bytes-1-i)));
    return sf_transfer(s,b,0,1+d->address_bytes,keep);
}
int sf_read(struct sf_ip *s,const struct sf_device *d,uint32_t a,void *data,size_t n){
    if(!s || (!data&&n) || !valid_range(d,a,n))return SF_ARGUMENT;
    if(!n)return SF_OK;
    int e=header(s,d,d->read_opcode,a,1);if(!e)e=sf_transfer(s,0,data,n,0);
    if(e)(void)sf_release(s);
    return e;
}
int sf_program(struct sf_ip *s,const struct sf_device *d,uint32_t a,const void *data,size_t n){
    if(!s || (!data&&n) || !valid_range(d,a,n) || !d->page_size)return SF_ARGUMENT;
    const uint8_t *p=data;int e=sf_wait_ready(s);if(e)return e;
    while(n){
        size_t part=d->page_size-a%d->page_size;if(part>n)part=n;
        if((e=write_enable(s)))return e;
        e=header(s,d,d->program_opcode,a,1);if(!e)e=sf_transfer(s,p,0,part,0);
        if(e){(void)sf_release(s);return e;}
        if((e=sf_wait_ready(s)))return e;
        p+=part;n-=part;a+=(uint32_t)part;
    }
    return SF_OK;
}
int sf_erase(struct sf_ip *s,const struct sf_device *d,uint32_t a){
    if(!s || !valid_range(d,a,1) || !d->erase_size || a%d->erase_size)return SF_ARGUMENT;
    int e=sf_wait_ready(s);if(e)return e;
    if((e=write_enable(s)))return e;
    e=header(s,d,d->erase_opcode,a,0);return e?e:sf_wait_ready(s);
}
