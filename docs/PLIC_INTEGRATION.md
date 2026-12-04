# PLIC 接入

PLIC 以 `feat/i2c-integration` 为基础，在本地 `feat/plic-integration` 中接入。
寄存器基址 `0x0c000000`，UART/I²C 分别使用 ID 1/2；claim/complete、优先级、
阈值及扩展队列接口见 [IP 说明](../ip/plic/README.md)。未增加封装引脚。

PLIC 保留 31 个可配置源；SoC 未接的源绑零。机器外部中断通知在 SoC 入口寄存
一拍，避免仲裁树与 CPU 异常/取指路径串联。claim 不缓存，始终使用当前 pending。
中断通知撤销有一拍延迟，处理函数允许 claim 返回 0；设备条件先清除，再 complete。

## 独立 IP 评估

相同 CX55 七角、0.2 ns setup/0.1 ns hold 不确定性、50 fF 输出负载，
Yosys/ABC 映射并完成最短路径修复后的结果：

| 实现 | 面积 µm² | 单元数 | 最慢 setup 推导周期 |
|---|---:|---:|---:|
| ECOS 原版 | 10,092.04 | 3,885 | 3.1168 ns |
| 修正语义的线性参考 | 7,836.92 | 3,326 | 15.2889 ns |
| 当前平衡树 | 7,775.32 | 3,256 | 4.7285 ns |

当前面积较原版减少约 23%；不宣称独立最高频率比原版更高。原版有额外候选/结果
流水级，并存在较早 claim 无法 complete、排队边沿自行消耗的限制。
当前实现保留即时 claim，采用独立在服务状态，修复这两项行为；与修正线性参考
相比，仲裁周期缩短约 69%。另一个先求最大优先级再编码 ID 的候选约 6.59 ns，
未选为默认。约 211 MHz 仅是独立 IP 的预布局 setup 推导上限。

## SoC 配置与结果

推荐维持 SYS 125 MHz / SPI 62.5 MHz，UART 除数 68；基础 make 入口为 100 MHz。
修复后的内部 SoC 为 0.600953 mm²、67,265 个单元；带 11 个 N55 信号 IO 的
电气评估为 0.700280 mm²、70,654 个单元，均含 32 个 SRAM 宏。
面积是 Liberty 实例面积之和，不是 die 面积。

| SYS / SPI | 芯片五角最差 setup | 最差 hold |
|---|---:|---:|
| 100 / 50 MHz | +2.5781 ns | +0.0251 ns |
| 125 / 62.5 MHz | +1.5781 ns | +0.0251 ns |
| 150 / 75 MHz | +0.1866 ns | +0.0251 ns |

Flash/板级输入预算固定 8.1 ns、包外负载 5 pF。150 MHz 为低裕量探索点，
不升级为推荐配置。所有匹配角检查 setup、hold、电气规则并逐项审计未约束端点。

## 复现

```sh
make -C ip/plic acceptance mmio
make rv32-test rv32-lint rv32-peripheral-formal rv32-timer-test rv32-timer-gate-test
python3 ip/i2c/sim/mmio.py
python3 sim/rv32/soc_synth.py
python3 sim/rv32/soc_close.py
python3 sim/rv32/chip_synth.py
python3 sim/rv32/chip_close.py
python3 sim/rv32/chip_sweep.py
python3 sim/rv32/soc_gate.py --build-only
python3 sim/rv32/frequency.py --profiles rtl vendor chip gate --half-periods 5000 4000 --delays 7000 8100 --jobs 4
python3 sim/rv32/plic_acceptance.py
```

IP 计分板每个版本检查 250,634 周期、2,179 次领取；两项故障注入必须失败。
原版真实 RTL 用例复现既有完成限制；参考/优化等价和最终修复网表等价分别证明。
实际外设总线检查 40,009 次请求、239,621 拍响应背压及 UART 中断领取/完成。
集成入口要求 100/125 MHz × 7/8.1 ns × RTL/原厂 SRAM/IO 包装/修复网表的
16 组回归及三项负向配置检测，并核对对应输入哈希。
计时器证明、覆盖、负例和 RTL/网表逐周期检查另行保留。

证据位于 `build/plic/` 及 `build/rv32_{soc,chip}/`。本轮不重新记账 CPU 历史
全套形式证明，不包含标准单元/IO SDF 或布线、真实 CTS、寄生、OCV 签核。
