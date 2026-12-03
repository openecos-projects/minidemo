# 原版 RTL

源目录为 `ECOS_SoC1`：

- `core/ysyx_25010028.v` → `ysyx_25010028.v`
- `old_ip/uart/rtl/` → `old_ip/uart/rtl/`
- `old_ip/spi/rtl/` → `old_ip/spi/rtl/`

本目录16个Verilog文件均逐字节保留源文件，保留版权和许可声明。
从old_release根目录执行 `make check-vendor` 检查 `SHA256SUMS`。
独立的 `rtl/include/soc_define.sv` 仅提供SPI所需的32位APB配置。

CPU有16个通用寄存器，只支持实现中的小型指令子集。
UART封装通过include引入内部UART16550模块；SPI封装使用原始spi_top、
spi_shift及spi_clgen。原版文件未经性能优化或接口修改。
