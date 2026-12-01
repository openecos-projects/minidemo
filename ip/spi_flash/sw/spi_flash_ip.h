#ifndef SPI_FLASH_IP_H
#define SPI_FLASH_IP_H
#include <stddef.h>
#include <stdint.h>
/* Provide barriers in the platform MMIO accessors if the CPU can reorder IO. */
#ifndef SF_MMIO_READ
#define SF_MMIO_READ(p) (*(volatile uint32_t *)(p))
#define SF_MMIO_WRITE(p,v) (*(volatile uint32_t *)(p)=(v))
#endif
struct sf_ip { volatile uint32_t *csr; uint32_t poll_limit; uint8_t mode; };
/* These are device protocol parameters, not properties of the controller. */
struct sf_device {
    uint32_t page_size, erase_size;
    uint8_t address_bytes, read_opcode, program_opcode, erase_opcode;
};
enum { SF_OK=0, SF_ARGUMENT=-1, SF_TIMEOUT=-2, SF_DEVICE=-3 };
int sf_init(struct sf_ip *s, uintptr_t csr_base, uint32_t poll_limit);
int sf_configure(struct sf_ip *s, unsigned map_div, unsigned command_div,
                 unsigned cs_high_clocks, unsigned chip, unsigned map_opcode,
                 unsigned address_bytes, unsigned dummy_clocks, int streaming);
/* The caller must serialize access. Between keep_cs calls, no other client may use this IP. */
int sf_transfer(struct sf_ip *s, const uint8_t *tx, uint8_t *rx, size_t bytes, int keep_cs);
int sf_release(struct sf_ip *s);
int sf_read_id(struct sf_ip *s, uint8_t id[3]);
int sf_read_status(struct sf_ip *s, uint8_t *status);
int sf_wait_ready(struct sf_ip *s);
int sf_read(struct sf_ip *s, const struct sf_device *d, uint32_t address, void *data, size_t size);
int sf_program(struct sf_ip *s, const struct sf_device *d, uint32_t address, const void *data, size_t size);
int sf_erase(struct sf_ip *s, const struct sf_device *d, uint32_t address);
/* Typical 3-byte 0x03/0x02/0x20 profile. Check your actual part before use. */
extern const struct sf_device sf_n25q128;
#endif
