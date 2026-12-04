# Timer 接入

独立 IP 先完成验证与优化后，在 `feat/timer-integration` 接入 SoC。
寄存器基址 `0x10003000`、64 字节窗口，PLIC ID 4；机器 `mtime/mtimecmp` 保持独立。
完整寄存器和原版差异见 [Timer IP](../ip/timer/README.md)。

GPIO6 经 PINMUX 备用输入提供外部计数源，GPIO7 提供捕获源；设置对应 IOFCFG=1、
PADDIR/备用方向为输入。Timer 内部两级同步，STA 仅放开包外输入到首级 D 的路径，
同步器后级和 PINMUX 配置寄存器路径保持约束。无需增加信号 pad。

固件测试内部定时 IRQ、外部脉冲计数和连续 period/high 捕获。测试环境在 UART
`Timer capture ready` 后提供 64 SYS 周期、24 SYS 周期高电平的独立输入，固件读取
实测值并检查；真实包顶层经过 N55 输入模型。

```sh
make -C ip/timer acceptance
python3 ip/timer/sim/mmio.py
make rv32-lint rv32-test rv32-chip-test rv32-vendor-test
make rv32-peripheral-formal rv32-timer-test rv32-timer-gate-test rv32-peripheral-audit
python3 sim/rv32/soc_synth.py && python3 sim/rv32/soc_close.py
python3 ip/gpio/eval/pad_timing.py
python3 sim/rv32/chip_synth.py && python3 sim/rv32/chip_close.py && python3 sim/rv32/chip_sweep.py
python3 sim/rv32/soc_gate.py --build-only
python3 sim/rv32/frequency.py --profiles rtl vendor chip --jobs 8
python3 sim/rv32/frequency.py --profiles gate --half-periods 4000 3333 --delays 8100 --jobs 2
python3 sim/rv32/ip_acceptance.py --ip timer
```

固件变更时频率脚本会拒绝过期缓存，先把 `build/rv32_soc/frequency` 移至另一份
生成结果目录再重跑。SoC 验收同时要求既有 I²C/PLIC/GPIO 的 MMIO 证据与当前源一致。
GPIO 接口预算与 TT 验证范围见 [pad 时序](GPIO_PAD_TIMING.md)；预布局结果不代表物理签核。

当前整机预布局数据见 [后端评估](../backend/rv32/README.md)。
