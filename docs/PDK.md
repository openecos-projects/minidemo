# ICS55 工艺配置

使用 `openecos-projects/icsprout55-pdk` main 的固定提交
`daa0e7a246a81aac8c7cdc4eeb2bd4eacac7452e`，标准单元为 9TSVT，IO 为 CDG。
构建使用固定输入，不自动跟随 main 更新。模型来源见
[记录](../lib/vendor/IC055L_GPIO3P3V_CDG.provenance.json)。

`rv32_asic_top` 包含 19 个 CDG 信号 pad、32 个 SRAM 宏及 1 个 1024×32 ROM 宏。ROM 的 GDS、LEF、五角库和初始化内容见
[Boot ROM](../ip/bootrom/README.md)。I²C 以 A=0、OE=~release_line
实现开漏；GPIO 接收器常开以支持读回。固定输出的接收器关闭，C 端悬空。
实际宏配置见 [IO 说明](../lib/README.md)。

```sh
python3 sim/asic/cdg_check.py
python3 sim/asic/fixed_output_check.py
make rv32-chip-test
```

后端运行顺序、库和约束见 [9T/CDG 流程](../backend/ics55_main/README.md)，
固定配置结果见 [评估报告](../backend/ics55_main/RESULTS.md)。
内部 SoC 执行布局、CTS、信号布线及估算 RC 时序检查；带 IO 顶层执行综合、五角预布局 STA 和数字功能回归。
未完成完整 IO/PG/ESD 环、foundry DRC/LVS、寄生提取及多角物理签核。
