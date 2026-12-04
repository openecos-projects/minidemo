# Timer 集成说明

寄存器基址 `0x10003000`。完整寄存器及参数见 [IP 契约](../ip/timer/README.md)。

64 字节窗口、PLIC ID 4。机器 mtime/mtimecmp 独立。
GPIO6 备用输入作为外部计数源，GPIO7 作为捕获源；设置 IOFCFG 并释放输出。输入经过 Timer 两级同步。


芯片使用 N55 IO，电气配置见 [IO 说明](../lib/README.md)。

## 验证

固件检查定时中断、外部边沿计数和连续 period/high 捕获。主机提供周期 64、高电平 24 个 SYS 周期的输入，固件核对测量结果。

```sh
make -C ip/timer acceptance
python3 ip/timer/sim/mmio.py
make rv32-lint rv32-test rv32-vendor-test rv32-chip-test
```

完整系统验收入口为 `python3 sim/rv32/ip_acceptance.py --ip timer`；运行顺序及依赖见 [后端说明](../backend/rv32/README.md)。

证据须匹配实际 RTL、固件、模型、约束和库。数字模型不覆盖模拟亚稳态、电压阈值或板级负载；物理签核单独进行。
