# GPIO/PINMUX 集成说明

寄存器基址 `0x10002000`。完整寄存器及参数见 [IP 契约](../ip/gpio/README.md)。

64 字节窗口、8 位 GPIO、PLIC ID 3。复位后方向为输入，选择 GPIO 功能。
GPIO0 的 ALT0 为 UART TX、ALT1 为机器定时器 IRQ；输入读回和备用输入语义见 IP 契约。


芯片使用 N55 IO，电气配置见 [IO 说明](../lib/README.md)。

## 验证

独立模型检查 1/8/16/32 位配置、四类事件、清除竞争、原子输出和复用。系统程序检查实际 pad 回环、中断与响应背压。

```sh
make -C ip/gpio acceptance
python3 ip/gpio/sim/mmio.py
make rv32-lint rv32-test rv32-vendor-test rv32-chip-test
```

完整系统验收入口为 `python3 sim/rv32/ip_acceptance.py --ip timer`；运行顺序及依赖见 [后端说明](../backend/rv32/README.md)。

证据须匹配实际 RTL、固件、模型、约束和库。数字模型不覆盖模拟亚稳态、电压阈值或板级负载；物理签核单独进行。
