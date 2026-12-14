# ICS55 IO

RV32 芯片入口 `rtl/rv32_chip.f` 使用 `PDK_CX55_CDG`，通过现有 `tc_io.sv`
实例化 PDK main 的 `PDBSDU`。输入模式 OE=0、IE=1；输出模式 OE=1、IE=0；
PU=PD=0，S2:S1:S0=011（8 mA）。普通输入 ST=0，复位输入 ST=1。
外部时钟直接输入；本顶层不使用晶振或 PLL。

原厂模型 `vendor/IC055L_GPIO3P3V_CDG.v` 保持原文，来源 SHA 与文件校验和见
[来源记录](vendor/IC055L_GPIO3P3V_CDG.provenance.json)。它来自
`openecos-projects/icsprout55-pdk` main 提交 `daa0e7a246a81aac8c7cdc4eeb2bd4eacac7452e`。

Verilator 使用 `sim/asic/cdg_functional.v`；Icarus 直接运行原厂开关级模型。
执行 `python3 sim/asic/cdg_check.py` 对照原厂模型、数字适配器及参考配置，包含 528 组四态用例、开漏线释放/外部拉低读回及两个必须失败的负向控制。
此验证覆盖数字行为，不验证模拟迟滞、驱动强度、ESD 或电源可靠性。

综合必须使用实际 IO Liberty/LEF/GDS，不能综合功能适配器，也不能用
PDK_BEHAV 替代物理 IO。核电源 1.2 V、IO 电源 3.3 V；PG、POC、ESD、角单元、
电源 pad、填充及封装连接由后端按 CDG 视图构建并检查。


I²C 的实际包装 `rtl/i2c_pad.sv` 在 CDG 模式使用 A=0、OE=~release_line、IE=1、ST=1。
线路释放时不驱动高电平；板级上拉必需，仲裁/延展读回保持有效。上述四态测试直接实例化此包装。

GPIO 的 CDG 包装保持 IE=1，因此输出时仍读回 pad。OE=enable，A=data，ST=0；
四态用例同时直接检查实际 `ecos_gpio_pad` 的读回及驱动行为。

固定输出专项检查：`python3 sim/asic/fixed_output_check.py`，覆盖两种模型各 512 次四态检查和两个必须失败的负向控制。

存储宏位于 `sram/` 和 `rom/`。4 KiB 同步 Boot ROM 为 ICS55 编译器生成的
`ics55_ecos_rom_1024x32_m8_b1_vt1_ports`，包含 GDS、LEF、库、模型与内容校验记录。
物理综合直接实例化该宏；普通 RTL 仿真使用同内容的行为表。
配置、生成内容检查与模型验证见 [Boot ROM](../ip/bootrom/README.md)。
