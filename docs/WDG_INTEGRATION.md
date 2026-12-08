# WDG 与复位管理接入

`feat/wdg-integration` 基于 PWM 分支，包含此前全部 IP。当前 IO 已迁移至 CDG，
实现与签核状态见 [ECC 评估](../backend/ecc/README.md)。本页接入验收中的预布局、
门级和 N55 TT 数据绑定原 WDG 接入版本，不作为 CDG/9T 的物理通过结论。
独立契约、原版差异、计分板和性能见 [WDG IP](../ip/wdg/README.md)。

| 项目 | 当前配置 |
|---|---|
| WDG MMIO | `0x10005000`，64 字节窗口 |
| 复位管理 MMIO | `0x10006000`，64 字节窗口 |
| 外部 tick | GPIO5 的备用输入，IOFCFG bit5=1，方向设为输入 |
| 超时动作 | 整个内部 SoC 暖复位，包括核、总线和外设 |
| 暖复位保持 | 16 个 SYS 周期，系统复位由专用触发器输出 |
| 原因寄存器 | 冷复位域保存；暖复位不清除；软件 W1C |
| 信号 IO | 19 个，未增加 pad |

复位管理偏移 0x00 为原因位图：bit0 外部冷复位、bit1 WDG、bit2 软件复位。
偏移 0x04 写 `0x52535421` 发起软件复位；错误 key 返回总线错误。0x08 只读 ID
为 `0x52535401`。仅接受对齐 32 位数据访问，其他偏移、取指、部分写及写 ID 报错。
新事件与原因清除同拍时，新事件优先；冷复位仅保留冷复位原因。

外部包顶层保留两级异步置入/同步释放，内部控制器再保持 16 个周期。软件复位在
MMIO access 时触发，可以中止其自身尚未退休的写事务；重启从复位 PC 开始。
SRAM 宏内容不做硬件清零；复位中止未完成事务的响应，但已发出的 SRAM 写可能完成，
不能把复位视为写回滚。启动代码重新搬运程序和初始化 BSS。
复位管理控制器不受自身输出复位，从而避免请求消失导致短复位脉冲或原因丢失。

当前 WDG 与系统共用 SYS；GPIO5 提供外部 tick，不提供独立时钟域。可以恢复软件
死循环，不能检测 SYS 停止。主时钟须在复位期间持续运行，以完成复位释放和 SPI 安全收尾。
没有增加独立预超时 IRQ，也未占用 PLIC 中断号。

## 复现

```sh
make -C ip/wdg acceptance
python3 ip/wdg/sim/mmio.py
make rv32-lint rv32-test rv32-vendor-test rv32-chip-test
make rv32-peripheral-formal rv32-timer-test rv32-timer-gate-test rv32-peripheral-audit
python3 sim/rv32/soc_synth.py && python3 sim/rv32/soc_close.py
python3 sim/rv32/flash_budget.py
python3 ip/gpio/eval/pad_timing.py
python3 sim/rv32/chip_synth.py && python3 sim/rv32/chip_close.py && python3 sim/rv32/chip_sweep.py
python3 sim/rv32/soc_gate.py --build-only
python3 sim/rv32/frequency.py --profiles rtl vendor chip --jobs 6
python3 sim/rv32/frequency.py --profiles gate --half-periods 4000 3333 --delays 8100 --jobs 2
python3 sim/rv32/wdg_reset_stress.py --profile rtl
python3 sim/rv32/wdg_reset_stress.py --profile gate
python3 sim/rv32/ip_acceptance.py --ip wdg
```

验收同时要求 I²C/PLIC/GPIO/Timer/PWM 的实际 MMIO 证据匹配当前集成 RTL；这些
脚本入口分别为 `ip/<name>/sim/mmio.py`。改动固件时先归档旧的频率产物目录，不能
复用过期固件缓存。统一结果在 `build/wdg/soc_acceptance.json`。

固件从冷启动开始正常喂狗，然后故意停止喂狗；WDG 复位后检查原因 3，再发软件复位，
再次启动检查原因 7 并清除，随后执行 SRAM、M 扩展、Flash、机器中断、全部已有外设
及 UART 退出测试。主机严格检查完整 UART 字符序列；丢失任何一次启动或原因错误均失败。
MMIO 专项另测锁保护、非法访问、GPIO5 边沿计数和响应背压期间请求只发生一次。
复位控制器的保持时长和原因位使用独立参考模型与归纳证明检查。

当前物理实现入口见 [ECC 后端](../backend/ecc/README.md)，
[OpenROAD 对照](../backend/physical/README.md)单独保留。各自的功能、时序、
物理检查和工艺覆盖分别报告，不能相互替代。

Flash 在途复位压力用例使用独立编译的固件，在等待超时期间持续读 Flash。引脚模型
只在已宣告的 WDG 窗口允许一次提前撤销 CS，仍检查所有时钟/数据/片选时序；
必须观察到一次非空未完成读事务和完整重启结果。默认回归的完整事务检查不放宽。

## 验收配置

当前 `PASS_WDG_SOC` 要求以下证据全部匹配源和产物摘要：

- WDG 独立计分板通过 34,737,958 个周期，7 个错误实现负控均被检出；
  参考/优化/映射等价、阈值引理和默认 16 周期复位保持归纳证明通过。
- 实际 MMIO 通过 14,022 个请求和 83,713 个响应背压周期；软件复位与原因清除
  请求各只发生一次。已有 I²C/PLIC/GPIO/Timer/PWM 的独立和接入验收继续通过。
- RTL、原厂 SRAM 模型、IO 顶层在 100/120/125/150 MHz 与两种 Flash 延迟下共
  24 组通过；125/150 MHz 门级再通过两组。三项频率/延迟负控均被检出。
- Flash 在途复位另有 RTL 100/150 MHz 和门级 150 MHz 三组通过。
- 内部 SoC 五角、三个主频共 15 个预布局 STA 视图闭合；带 IO 的 TT 四个主频闭合。

门级标准单元为 Liberty 导出的逻辑模型，SRAM 保留原厂模型内部定时事件；
这些门级回归没有回标互连或标准单元 SDF。CPU 源未修改，本轮不重复声称完成
历史 CPU 全证明链。物理试跑必须单独检查其状态，不能用上述 PASS 代替。
