# 原版 IP 来源

CPU、UART、原版 SPI Flash 控制器来自 `ECOS_SoC1`。
`old_ip/` 子目录保留源目录结构：

- `old_ip/uart/rtl/uart_apb.v` 及 `uart16550/*.v`：完整 UART 16550 RTL。
- `old_ip/spi/rtl/*.v`：`spi_flash`、`spi_top`、`spi_shift`、`spi_clgen` 及宏定义。

所有导入到 `rtl/vendor/old_ip/` 的 `.v` 文件均逐字节保持原样，版权和许可声明保留。
从项目根目录执行 `sha256sum -c rtl/vendor/SHA256SUMS` 检查。
最小 `soc_define.sv` 配置单独放在 `rtl/include/`，并非原顶层配置的完整副本。
原版 IP 的 Verilator 兼容告警在 `sim/vendor.vlt` 中按文件说明及豁免。

默认 `SPI_VARIANT=fast` 使用单独实现的 `rtl/spi_fast/spi_flash.v`：APB
Flash 读直接转换成 N25Q Fast Read `0x0B`，不修改或覆盖 vendor 下的原版
IP。`make SPI_VARIANT=legacy test` 选择old_ip配置。

下面是 CPU 的详细说明。

`ysyx_25010028.v` 原样复制自：

```
ECOS_SoC1/core/ysyx_25010028.v
```

复制时源仓库 HEAD：`7a14086e2be624c157420cca381194ca47a65b84`。
复制的是工作区中的文件，内容以 SHA-256 为准：

```
514cd8a5bce1e4015d660fe5c6431de4423c0f45a10092c4ae6f7ed1facb404f
```

没有修改 CPU，不引用原仓库的 MemBridge。
文件保留了原始 CRLF 和末尾无换行的形式，因此 Makefile 屏蔽
`EOFNEWLINE` 格式告警。`DECLFILENAME`、`UNUSEDSIGNAL`、`UNUSEDPARAM`
也被屏蔽，以兼容原核的单文件多模块和未使用接口。
UART/SPI 的已审核告警见 `sim/vendor.vlt`，其他告警仍导致失败。

该核只有 16 个通用寄存器，译码实现为一个很小的指令子集：
`ADDI`、`JALR`、`LW`、`SW`、`ADD`、`LUI`、`SB`、`LBU`、`CSRRS`、`CSRRW`。
不能视为完整 RV32E 核；尤其不支持条件分支、JAL、AUIPC、压缩指令。
demo 只使用上述基础指令，不使用 CSR。
