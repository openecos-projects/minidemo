#include <stdint.h>
uint32_t host_read(uintptr_t address);
void host_write(uintptr_t address, uint32_t value);
#define SF_MMIO_READ(p) host_read((uintptr_t)(p))
#define SF_MMIO_WRITE(p,v) host_write((uintptr_t)(p),(v))
