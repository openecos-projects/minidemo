# I²C 集成说明

寄存器基址 `0x10001000`。完整寄存器及参数见 [IP 契约](../ip/i2c/README.md)。

支持对齐完整 32 位数据访问；窗口内未实现寄存器读零、写无作用。
SCL/SDA 使用开漏线路，输入接回实际引脚，板级上拉必需。控制器只使用 SYS 时钟。

I²C 中断使用 PLIC ID 2，UART 使用 ID 1。
固件 PSCR=124，在 SYS 100 MHz 下名义位频为 160 kHz；实际吞吐还受同步、滤波、软件和延展影响。

芯片使用 N55 IO，电气配置见 [IO 说明](../lib/README.md)。

## 验证

固件执行 16 字节写、重复起始读回及命令中断应答，主机注入 SCL 延展。MMIO 检查非法请求和响应背压。

```sh
make -C ip/i2c acceptance
python3 ip/i2c/sim/mmio.py
make rv32-lint rv32-test rv32-vendor-test rv32-chip-test
```

完整系统验收入口为 `python3 sim/rv32/ip_acceptance.py --ip timer`；运行顺序及依赖见 [后端说明](../backend/rv32/README.md)。

证据须匹配实际 RTL、固件、模型、约束和库。数字模型不覆盖模拟亚稳态、电压阈值或板级负载；物理签核单独进行。
