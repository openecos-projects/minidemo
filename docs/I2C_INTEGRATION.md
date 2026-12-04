# I²C 集成与评估

RV32 主线增加 ECOS_SoC2609 的 I²C 主控制器；原文件保存在 `ip/i2c/vendor/`，
等价优化副本在 `ip/i2c/rtl/`。简单核演示目标不变。CPU、UART 和 spi_fast RTL
在本次接入中未修改。IP 接口和行为见 [IP 说明](../ip/i2c/README.md)。

## 系统接口

寄存器窗口为 `0x10001000..0x1000103f`，仅支持对齐的 32 位完整字访问。
取指、非对齐、部分字节及窗口之外的访问返回错误；未实现的窗口内寄存器遵循
原 IP 的读零/写无作用行为。APB 只在访问阶段发起，响应背压不会重复执行命令。

当前 I²C IRQ 与 UART IRQ 分别接 PLIC 的 ID 2 和 ID 1。固件通过 claim/complete
分发外部中断；本页评估表是 I²C 接入提交的结果，后续结果见 PLIC 接入说明。示例完成 16 字节写、重复起始读回及逐命令 IRQ 应答，
输出 `I2C read/write and IRQ PASS`，随后继续 UART 收发和 q 退出测试。
主机模型还注入 SCL 延展；独立 MMIO 测试覆盖非法访问和背压。

芯片顶层增加 `i2c_scl/i2c_sda` 双向信号，共 11 个 N55 信号 IO。
开漏使用 OD=1、OE=IE=1、CS=0、内部上下拉关闭；须由板级上拉。
输入同步器首级为异步例外，后续同步/滤波/控制路径仍做 STA。
内部顶层分别导出线路输入和高有效释放控制；未使用 SCL 作内部生成时钟。

## 确定配置与结果

推荐 SYS 125 MHz / SPI 62.5 MHz，UART 除数 68；基础 make 目标保持 100 MHz。
I²C 固件 PSCR=124，对应 SYS 100/125 MHz 下名义 160/200 kHz。
面向最高 400 kHz 的应用，可在 125 MHz 下取 PSCR=62；实际位频约 372 kHz，
同步、滤波、软件间隔和从机延展会降低有效字节吞吐。

相同 CX55 流程、预布局修复后的实例面积与单元数：

| 边界 | 接入前 | 当前 | 增量 |
|---|---:|---:|---:|
| 内部 SoC 面积 | 0.591859 mm² | 0.593937 mm² | 0.002078 mm²，约 0.35% |
| 内部 SoC 单元 | 63,588 | 64,147 | 559 |
| 带 IO 电气评估面积 | 0.673839 mm² | 0.693700 mm² | 0.019861 mm²，约 2.95% |
| 带 IO 电气评估单元 | 66,610 | 67,720 | 1,110 |

单元数去掉 Yosys 元数据，包含 32 个 SRAM；芯片层还包含 11 个 IO 和电气缓冲树。
面积为 Liberty 实例面积之和，不是 die 面积；芯片层增量包括新增 IO 及缓冲树调整。
接入前数据来自同一开发基线的已有评估，完整原始产物仅作本地对照归档。

| SYS / SPI | 内部 SoC 最差 setup | 带 IO 最差 setup | 带 IO 最差 hold |
|---|---:|---:|---:|
| 100 / 50 MHz | +3.6239 ns | +2.5618 ns | +0.0251 ns |
| 125 / 62.5 MHz | +2.0664 ns | +1.5618 ns | +0.0251 ns |
| 150 / 75 MHz | +0.7331 ns | +0.1884 ns | +0.0251 ns |

五个匹配标准单元/SRAM/IO 角均无电气违例；外部 Flash/板级预算固定 8.1 ns，
包外负载 5 pF。未约束端点按首级同步器、常量和生成时钟逐项核对。
150 MHz 仍属于低裕量探索配置。I²C 单元七角闭合结果见 IP 说明；约 378 MHz
只是独立 IP 的 setup 推导上限，不是整机推荐频率或 I²C 线速。

## 复现与证据边界

```sh
make -C ip/i2c acceptance
make rv32-test rv32-lint rv32-vendor-test rv32-chip-test
make rv32-peripheral-formal rv32-timer-test rv32-timer-gate-test rv32-peripheral-audit
python3 sim/rv32/soc_synth.py
python3 sim/rv32/soc_close.py
python3 sim/rv32/soc_gate.py
python3 sim/rv32/chip_synth.py
python3 sim/rv32/chip_close.py
python3 sim/rv32/chip_sweep.py
python3 sim/rv32/frequency.py --profiles rtl vendor chip gate --half-periods 5000 4000 --delays 7000 8100 --jobs 2
python3 sim/rv32/i2c_acceptance.py
```

当前专项验收包括 IP 完整回归、两层等价证明、四态原模型、实际 MMIO，
以及 100/125 MHz × 7/8.1 ns × RTL/原厂 SRAM/IO 包装/修复网表共 16 组整机配置。
三项整机负向配置检查过快 SCK、UART 配置错误和 Flash 过迟响应。
定时器/外设共 4 项归纳证明、19 个覆盖见证和进位错误反例均重跑并回放，
实际定时器 RTL/网表回归逐项相同。
外设形式模型两侧加入相同 I²C 实例，再共享自由返回值；它证明总线控制等价，
I²C 内部正确性由独立原版等价及引脚模型验证承担。

专项入口输出 `build/i2c/soc_acceptance.json`，不将历史 CPU 全套证明改写为本轮
重新完成的证明。CPU RTL 未变，本轮程序实际执行 M/C 指令及中断回归；完整统一
发布验收仍需运行 [统一入口](VERIFICATION.md) 的全部依赖。
标准单元和 IO 功能模型不回标 SDF，原厂 SRAM 保留内部时序事件。
I²C 开漏上拉的 RC/电压/板级时序、实际 CTS/寄生/OCV 和物理签核须在对应阶段验证。
