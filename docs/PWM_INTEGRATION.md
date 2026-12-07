# PWM 集成说明

寄存器基址 `0x10004000`。完整寄存器及参数见 [IP 契约](../ip/pwm/README.md)。

64 字节窗口、PLIC ID 5；GPIO1..4 的 ALT1 分别连接 PWM0..3。
IOFCFG 与 PINMUX 对应位均置 1，方向由备用输出使能提供。GPIO1 可通过外部连接回到 GPIO7 的 Timer 捕获输入。


芯片使用 N55 IO，电气配置见 [IO 说明](../lib/README.md)。

## 验证

固件设置 PSCR=2、CMP=40、CR0=10；Timer 应读到周期 120、高电平 90 个 SYS 周期。主机按实际引脚独立检查周期、占空比及端点通道。

```sh
make -C ip/pwm acceptance
python3 ip/pwm/sim/mmio.py
make rv32-lint rv32-test rv32-vendor-test rv32-chip-test
```

完整系统验收入口为 `python3 sim/rv32/ip_acceptance.py --ip wdg`；运行顺序及依赖见 [后端说明](../backend/rv32/README.md)。

证据须匹配实际 RTL、固件、模型、约束和库。数字模型不覆盖模拟亚稳态、电压阈值或板级负载；物理签核单独进行。
