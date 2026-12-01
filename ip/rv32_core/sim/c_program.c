#include <stdint.h>

static uint32_t values[64];
static volatile uint32_t result_signature;
static const unsigned char message[] = "hello ecos: rv32 pipeline and sram";

__attribute__((noinline)) static uint32_t crc32(const unsigned char *data, unsigned count) {
    uint32_t crc = 0xffffffffu;
    for (unsigned i=0;i<count;++i) {
        crc ^= data[i];
        for (unsigned bit=0;bit<8;++bit)
            crc=(crc>>1) ^ (0xedb88320u & (0u-(crc&1u)));
    }
    return ~crc;
}

__attribute__((noinline)) static uint32_t fibonacci(unsigned n) {
    if(n<2) return n;
    return fibonacci(n-1)+fibonacci(n-2);
}

int main(void) {
    uint32_t state=0x12345678u;
    for(unsigned i=0;i<64;++i) {
        state^=state<<13;state^=state>>17;state^=state<<5;
        values[i]=state;
    }
    for(unsigned i=1;i<64;++i) {
        uint32_t value=values[i];unsigned j=i;
        while(j && values[j-1]>value) {values[j]=values[j-1];--j;}
        values[j]=value;
    }
    for(unsigned i=1;i<64;++i) if(values[i-1]>values[i])return 1;
    if(fibonacci(12)!=144)return 2;
    uint32_t crc=crc32(message,sizeof(message)-1);
    if(crc!=EXPECTED_CRC)return 3;
    result_signature=crc^values[0]^values[63];
    return result_signature!=EXPECTED_SIGNATURE;
}
