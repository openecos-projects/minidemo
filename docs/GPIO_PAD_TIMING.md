# GPIO pad 时序

当前正式 IO 验收只使用 TT：核心 1.2 V、IO 3.3 V、25°C。
库文件为 `ICSIOA_N55_3P3_tt_1p2_3p3_25c.lib`，通过 `CX55_IO_LIB_DIR` 配置；
角选择集中在 [io_corners.json](../backend/rv32/io_corners.json)。标准单元/SRAM 的内部
SoC 多角评估独立保留，带 IO 结果不代表完整 PVT 签核。

GPIO 使用 `P65_1233_PBMUX`，IE=1、CS=1、OD=0、DS0=0、DS1=1，关闭上/下拉。
运行 `python3 ip/gpio/eval/pad_timing.py`，结果位于 `build/gpio/pad_timing/results.json`。
30 个配置覆盖五种外部负载、三种输入转换时间及数据/方向两种工作模式。

| 路径与条件 | TT 最大单元延迟 | TT 最大转换时间 |
|---|---:|---:|
| OE 固定为 1，数据 I → PAD，5 pF | 1.605697 ns | 1.430182 ns |
| 动态方向 OE → PAD，0.5 pF | 1.008983 ns | 1.548680 ns |

动态 OE 的表内检查及 5 pF 数据模式检查均无电气规则违例。整机保持 OE 动态控制，
使用 0.5 ns 最大输出延迟、0 ns 最小输出延迟，GPIO 外部负载为 0.5 pF。
STA 与验收直接要求原始转换时间/扇出违例数为零，不扣除任何 GPIO 例外。

数据弧的外部负载表为 1–10 pF、输入转换时间为 0.5–5 ns；方向弧为
0.01–0.5 pF、0.1–1 ns。脚本逐点标记表内/外推状态；表外负载点仅作敏感性分析。
当前 GPIO 0.5 pF 在方向弧负载范围内，数据弧会外推；最终负载必须结合实际板级及物理实现核验。
IO 功能仿真模型不包含这些模拟延迟。

TT 库 SHA-256：

`871e8c409a28c52406d9d6f8b0b14a2e10200f0035462fdcc5886bcc927113e1`

文件原样使用，不修改 foundry Liberty 数值。动态方向弧和整机 STA 的输入摘要均保存于报告。
