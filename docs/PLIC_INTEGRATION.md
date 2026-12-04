# PLIC 集成说明

寄存器基址 `0x0c000000`。完整寄存器及参数见 [IP 契约](../ip/plic/README.md)。

31 路、单 M 上下文；UART/I²C 分别为 ID 1/2。未连接源绑零。
外部中断通知在 SoC 入口寄存一拍，claim 使用当前 pending，因此允许返回 0；先清设备条件，再 complete。


## 验证

计分板检查优先级、同级排序、队列保持、多 ID 完成和非法访问。系统测试经实际总线领取并完成外设中断。

```sh
make -C ip/plic acceptance
python3 ip/plic/sim/mmio.py
make rv32-lint rv32-test rv32-vendor-test rv32-chip-test
```

完整系统验收入口为 `python3 sim/rv32/ip_acceptance.py --ip timer`；运行顺序及依赖见 [后端说明](../backend/rv32/README.md)。

证据须匹配实际 RTL、固件、模型、约束和库。数字模型不覆盖模拟亚稳态、电压阈值或板级负载；物理签核单独进行。
