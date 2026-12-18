# PLIC 集成说明

寄存器基址 `0x0c000000`。完整寄存器及参数见 [IP 契约](../ip/plic/README.md)。

31 路、单 M 上下文；UART、I²C、GPIO、通用 Timer、PWM 依次使用 ID 1..5。ID 6..31 未连接，绑零。
外部中断通知在 SoC 入口寄存一拍，claim 使用当前 pending，因此允许返回 0；先清设备条件，再 complete。


## 验证

计分板检查优先级、同级排序、队列保持、多 ID 完成和非法访问。系统测试经实际总线领取并完成外设中断。

```sh
make -C ip/plic acceptance
python3 ip/plic/sim/mmio.py
make rv32-lint rv32-test rv32-vendor-test rv32-chip-test
```

系统门级、STA 和物理检查使用 [9T/CDG 流程](../backend/ics55_main/README.md)。

证据须匹配实际 RTL、固件、模型、约束和库。数字模型不覆盖模拟亚稳态、电压阈值或板级负载；物理签核单独进行。
