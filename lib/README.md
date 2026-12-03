# CX55 N55 IO

`tc_io.sv` 和 `vendor/icsIOA_N55_3P3.v` 逐字节复制自
`ECOS_SoC2609/lib/`。源模型 SHA-256 为
`4f42f3b9ebfe9a424b6bdb3128c28b6eed5976f27d96cbf9dd7b156941635b8f`；
执行 `sha256sum -c lib/vendor/SHA256SUMS` 可检查副本。

芯片 filelist 定义 `PDK_CX55`，tc_io.sv 据此实例化真实 `P65_1233_PBMUX`。
输入模式OE=0、IE=1；输出模式OE=1、IE=0；PU=PD=0；DS1:DS0=1:0（8mA）。
普通输入使用CS=1（CMOS），外部复位输入使用CS=0（Schmitt）。时钟由外部提供，
本顶层不需要晶振或PLL单元。

原厂四态零延迟模型是 `vendor/icsIOA_N55_3P3.v`。其中 `pmos/nmos/rtran`
不能由当前Verilator 5.034解析；Icarus验收直接编译原模型。Verilator使用
`sim/asic/pbmux_functional.v`，它支持本工程的推挽/原生开漏、关闭上下拉和8mA配置。
适配器针对原模型进行了X/Z、输入/输出、CMOS/Schmitt四态逐例对照。
RV32 I²C 使用 `rtl/i2c_pad.sv`，OD=1、OE=IE=1、CS=0，始终读回实际线路，
上拉由板级提供。新增 256 组四态对照见 `ip/i2c/sim/pad.py`。

综合读取 `tc_io.sv`，通过 N55 IO Liberty 链接 P65_1233_PBMUX；不能综合仿真模型，
也不能使用 PDK_BEHAV 代替。与源模型配套的库文件为：

```
${CX55_IO_LIB_DIR}/ICSIOA_N55_3P3_tt_1p2_3p3_25c.lib
```

IO电源为3.3V、核电源为1.2V。IO库的PG pin为VDD、VDDIO、VSS、VSSIO；
Verilog信号模型没有显式引出PG连接，后端需使用匹配的LEF/GDS/Liberty完成
供电网络、POC/ESD和封装连接。
