# PWM 接入

`feat/pwm-integration` 基于已验收的 Timer 分支，包含 I²C、PLIC、GPIO 和 Timer。
原版 ECOS PWM 保存在 `ip/pwm/vendor`；独立优化、模型回归、等价证明与七角 STA
完成后才接入 SoC。完整语义及原版行为修正见 [PWM IP](../ip/pwm/README.md)。

| 项目 | 配置 |
|---|---|
| MMIO | `0x10004000`，64 字节窗口，仅对齐 32 位数据访问 |
| 中断 | PLIC source ID 5 |
| 输出 | GPIO1..4 的 ALT1，分别连接 PWM0..3 |
| 捕获回环 | GPIO1 → 外部连线 → GPIO7 → Timer CAP |
| 引脚数量 | 仍为 19 个信号 IO，PWM 复用 GPIO |

GPIO 对应 `IOFCFG` 位与 `IOFSEL` 位均置1时选择 PWM 输出，方向由备用输出使能提供。
GPIO6/7 的 Timer 输入复用不受影响。GPIO0 的 UART/机器定时中断复用保持可用。

固件检查 PWM 的 PLIC claim/complete，并设置 PSCR=2、CMP=40、CR0=10。
模型将真实 GPIO 输出回接捕获输入，Timer 必须读到周期 120、高电平 90 个 SYS 周期；
主机同时按引脚边沿独立检查周期/高电平和 0%/100% 端点通道。芯片测试从 N55 pad
输出取回环值，再经过捕获输入 pad，不使用 IP 内部计数作为答案。

```sh
make -C ip/pwm acceptance
python3 ip/pwm/sim/mmio.py
make rv32-lint rv32-test
make rv32-peripheral-formal rv32-timer-test rv32-timer-gate-test rv32-peripheral-audit
python3 sim/rv32/soc_synth.py && python3 sim/rv32/soc_close.py
python3 ip/gpio/eval/pad_timing.py
python3 sim/rv32/chip_synth.py && python3 sim/rv32/chip_close.py && python3 sim/rv32/chip_sweep.py
python3 sim/rv32/soc_gate.py --build-only
python3 sim/rv32/frequency.py --profiles rtl vendor chip --jobs 8
python3 sim/rv32/frequency.py --profiles gate --half-periods 4000 3333 --delays 8100 --jobs 2
python3 sim/rv32/ip_acceptance.py --ip pwm
```

最终验收还要求既有 I²C/PLIC/GPIO/Timer MMIO 回归与当前源码一致；变更固件时先归档
`build/rv32_soc/frequency`，避免使用旧频率固件缓存。评估细节和当前配置见
[后端说明](../backend/rv32/README.md)。当前 IO 采用 TT 角、原始电气规则无违例，接口条件见
[pad 时序](GPIO_PAD_TIMING.md)；仿真及预布局 STA 不代替布线后签核。

当前源绑定验收结果为 `PWM_SOC_ACCEPTANCE_PASS`：26 组整机功能测试、3 项负向测试、
15 个内部 SoC STA 视图、1 个芯片 TT 基准视图及 4 个带 IO 的 TT 频率视图通过其声明的检查。
完整网表在 125/150 MHz、8.1 ns Flash 输入预算下通过，执行周期与 RTL 一致；
PWM MMIO 检查 33,023 次请求和 198,833 个响应背压周期。默认基础运行 100 MHz，
开发推荐 125 MHz，150 MHz 仅作探索，带 IO 的 TT 结果不代表完整 PVT 或物理签核。
