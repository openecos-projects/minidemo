# ICS55 工艺配置

使用 `openecos-projects/icsprout55-pdk` main 的固定提交
`daa0e7a246a81aac8c7cdc4eeb2bd4eacac7452e`，标准单元为 9TSVT，IO 为 CDG。
构建使用固定输入，不自动跟随 main 更新。模型来源见
[记录](../lib/vendor/IC055L_GPIO3P3V_CDG.provenance.json)。

`rv32_asic_top` 包含 19 个 CDG 信号 pad 和 32 个 SRAM 宏。I²C 以 A=0、OE=~release_line
实现开漏；GPIO 接收器常开以支持读回。固定输出的接收器关闭，C 端悬空。
实际宏配置见 [IO 说明](../lib/README.md)。

```sh
python3 sim/asic/cdg_check.py
python3 sim/asic/fixed_output_check.py
make rv32-chip-test
```

后续建立匹配 9TSVT/CDG 的综合、STA、门级验证和物理实现流程；约束输入见 [实现约束](../backend/rv32/README.md)。
