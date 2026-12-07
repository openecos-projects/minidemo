# WDG 与复位管理 集成说明

寄存器基址 `0x10005000`。完整寄存器及参数见 [IP 契约](../ip/wdg/README.md)。

WDG 为 64 字节窗口；复位管理位于 0x10006000，窗口同为 64 字节。
GPIO5 提供可选外部 tick。内部暖复位覆盖处理器、总线及外设，保持至少 16 个 SYS 周期。


复位管理偏移 0x00 为原因位图：bit0 冷复位、bit1 WDG、bit2 软件复位；写 1 清除，新事件优先。
偏移 0x04 写 `0x52535421` 发起软件复位；0x08 为只读 ID `0x52535401`。非法地址、宽度或 key 报错。
软件复位可以中止自身尚未退休的写事务。SRAM 不清零，已发出的写可能完成；启动代码重建程序和 BSS。
WDG 共用 SYS，外部 tick 不构成独立时钟，不能检测 SYS 停止；复位期间 SYS 须持续运行。

## 验证

程序依次执行正常喂狗、超时重启、软件重启和整机自检；主机检查完整 UART 序列。MMIO 覆盖锁保护、非法访问和背压。独立模型及归纳检查复位保持时长和原因位。

```sh
make -C ip/wdg acceptance
python3 ip/wdg/sim/mmio.py
make rv32-lint rv32-test rv32-vendor-test rv32-chip-test
```

Flash 在途复位用例通过 `python3 sim/rv32/wdg_reset_stress.py --profile rtl` 执行。仅在明确的复位窗口允许一次未完成事务中止，其余协议检查保持有效。

完整系统验收入口为 `python3 sim/rv32/ip_acceptance.py --ip wdg`；运行顺序及依赖见 [后端说明](../backend/rv32/README.md)。

证据须匹配实际 RTL、固件、模型、约束和库。数字模型不覆盖模拟亚稳态、电压阈值或板级负载；物理签核单独进行。
