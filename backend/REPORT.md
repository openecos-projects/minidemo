# minidemo 全 SoC 约束评估

> 本文适用于简单核演示/外设评估配置，数值属于对应硬件版本的参考结果。
> RV32 主线的配置和复测边界见 [验证说明](../docs/VERIFICATION.md)。


交付目录 constraints/ 只包含 synthesis.sdc 和 sta.sdc。每个文件独立可用；按 ECOS_SoC2609 的主时钟、派生时钟、IO、例外分段组织。
默认集成为优化UART（uart_opt_uart_apb）和spi_fast。SYS=100 MHz（10 ns），SPI=50 MHz；spi_fast使用安全停钟和恢复等待。

| 约束 | CX55 工艺角 | 最差 setup ns | 最差 hold ns | 电气违例 |
|---|---|---:|---:|---:|
| synthesis | ff_cbest_1p32_125 | 4.4415 | 0.0543 | 0 |
| synthesis | ff_rcbest_1p08_125 | 4.2734 | 0.1220 | 0 |
| synthesis | ff_rcbest_1p32_m40 | 4.4570 | 0.0505 | 0 |
| synthesis | ss_cworst_1p08_m40 | 2.0896 | 0.2904 | 0 |
| synthesis | ss_rcworst_1p08_125 | 2.2246 | 0.2890 | 0 |
| synthesis | ss_rcworst_1p2_m40 | 4.1414 | 0.1604 | 0 |
| synthesis | typ_tt_1p2_25 | 4.2689 | 0.1244 | 0 |
| sta | ff_cbest_1p32_125 | 4.4373 | 0.0530 | 0 |
| sta | ff_rcbest_1p08_125 | 4.2683 | 0.1198 | 0 |
| sta | ff_rcbest_1p32_m40 | 4.4499 | 0.0500 | 0 |
| sta | ss_cworst_1p08_m40 | 2.1023 | 0.2853 | 0 |
| sta | ss_rcworst_1p08_125 | 2.2409 | 0.2893 | 0 |
| sta | ss_rcworst_1p2_m40 | 4.1344 | 0.1596 | 0 |
| sta | typ_tt_1p2_25 | 4.2629 | 0.1215 | 0 |

评价范围与结论：

- 按端点设置数据延迟，hold目标 50 ps；14 个视图最差 hold 为 0.0500 ns，已扣除 0.10 ns hold uncertainty。降低频率不能改善同沿 hold；预布局余量不能替代 CTS/RC/OCV 签核。
- CPU 寄存器的保持反馈仍正常检查；UART 级间和 SPI复位保持链均参与 hold 修复。各角实际最差路径以对应 sta.log 为准。
- Yosys/ABC 不直接解释 SDC。本流程使用相同的 10 ns 周期、输入驱动和 15 fF ABC 负载映射，再由 OpenSTA 实际加载两份完整 SDC，检查最终 50 fF 外部负载及所有 IO/例外。
- 已审核 Yosys 的寄存器堆初始解析越界提示：原模块默认 ADDR_WIDTH=1，但实际实例重新参数化为 ADDR_WIDTH=5、DATA_WIDTH=32；最终使用该参数化实例。最终 hierarchy/check 无黑盒或连接错误，未推导 latch。
- 对原始综合网表加入实际 CX55 输出/hold 缓冲，门换型数 0。约束没有因此放宽。实现缓冲的恒等函数经 Yosys SAT 证明；逐一核对全部原 cell 的连接、类型与时序单元。
- 变换检查覆盖 9381 个映射cell、2881 个实现缓冲。这个检查针对网表修复，不宣称完成 RTL 到门级的全设计形式等价。
- check_setup 的已审计提示仅包括：spi_sck 是时钟输出，不需要数据 output_delay；UART RX 第一级 D 是明确的异步例外；UART modem 固定电平寄存器的 D 为常量。无其他遗漏时钟或动态端点。
- 已从网表追踪验证：uart_rx 只到同步器第一级 D；spi_miso 只到 miso_sample/D。UART 级间和 CPU/APB 路径保持单周期检查。
- reset 不设置 false_path 或 case_analysis；要求外部复位控制器提供相对 SYS 上升沿 0.10–0.50 ns 的干净信号。CPU 同步复位及外设 recovery/removal 均参与检查。异步板级复位须先同步，约束不能代替该电路。
- 理想布线、无 pad/SPEF/CTS/SI/OCV；STA 传播已有标准单元时钟延迟，并计入 setup/hold uncertainty=0.20/0.10 ns。结果是预布局合理性/收敛验证，不能当成布局布线签核。

复现：从 minidemo 根目录运行 python3 backend/evaluate.py。
证据位于 out/final_sta、out/final_synthesis、out/repaired/repair_check.json。
两份约束独立 source 即可；STA 文件在有 SPEF 时应在读入寄生之后加载。
