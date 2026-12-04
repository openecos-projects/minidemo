# GPIO/PINMUX 接入

GPIO 在本地 `feat/gpio-integration` 分支上叠加于 `feat/plic-integration`。
SoC 配置 8 个 N55 双向信号 pad，PLIC 中断 ID 3；寄存器窗口为
`0x10002000..0x1000203f`。GPIO 默认方向输入、GPIO 功能选择；逐位读回、输出、
原子操作和中断寄存器定义见 [GPIO IP](../ip/gpio/README.md)。

芯片 pad 的 IE 常开、OD=0、CS=1、上/下拉关闭。CS=1 选择普通 CMOS 推挽 pad 模式；
RX/TX/SCK 等启动关键专用引脚
保持独立。PINMUX 的备用功能0在 GPIO0 输出 UART TX，备用功能1输出 timer IRQ；
输入按位返回给 GPIO IP，备用输入另有独立 `alt_i` 接口。

## 优化评估

CX55 七角、相同 APB/引脚约束、0.2 ns setup/0.1 ns hold 不确定性和 50 fF 输出负载，
读寄存器比较四种读选择结构后采用高地址先分组的列译码。原版还复用了全局仲裁树；
对这个32位、每位独立事件的设计，高低地址分组 mux 更快。修复后映射结果：

| 版本 | 面积 µm² | 单元数 | setup 推导周期 |
|---|---:|---:|---:|
| ECOS 原版 | 5,629.68 | 1,997 | 2.7239 ns |
| 修正事件语义、平坦读 mux 参考 | 5,796.56 | 2,230 | 2.9555 ns |
| 分组读 mux 优化版 | 5,918.36 | 2,510 | 2.5977 ns |

对比原版，当前版本约多 5% 面积但约快 5%。新增单元用于逐路 pending、清除/事件
竞争保留和原子输出；面积换取并行 GPIO 事件语义和更短地址到读数据路径。
不把独立 GPIO 的约 385 MHz setup 推导频率解释成整机时钟能力。

## SoC 结果

基础 SYS 100 MHz / SPI 50 MHz，推荐开发配置 SYS 125 MHz / SPI 62.5 MHz。
现有全动态五角 STA 的核心 setup/hold 通过，但有八项 GPIO pad max-transition 原始违例。
进一步拆分路径发现慢值来自方向使能弧；OE 固定时的 I → PAD 数据弧在 5 pF 下最坏
延迟 2.631 ns、转换 2.235 ns。完整边界及重跑入口见 [GPIO pad 时序](GPIO_PAD_TIMING.md)。
250 ns/0.5 pF 只是既有动态方向探索预算，不构成物理签核豁免。

SoC 使用 8 个 GPIO、总计 19 个 N55 IO 和 32 个 SRAM 宏；面积为 Liberty 实例面积和，
不是 die 面积。`python3 sim/rv32/gpio_acceptance.py` 绑定当前源及数字验证证据，
其中允许的 GPIO pad 例外不能被解释为电气规则全部通过。

## 验证入口

```sh
make -C ip/gpio acceptance mmio pads
make rv32-test rv32-lint rv32-vendor-test rv32-chip-test
make rv32-peripheral-formal rv32-timer-test rv32-timer-gate-test rv32-peripheral-audit
python3 ip/i2c/sim/mmio.py
python3 ip/plic/sim/mmio.py
python3 sim/rv32/soc_synth.py && python3 sim/rv32/soc_close.py
python3 sim/rv32/chip_synth.py && python3 sim/rv32/chip_close.py && python3 sim/rv32/chip_sweep.py
python3 sim/rv32/soc_gate.py --build-only
python3 sim/rv32/frequency.py --profiles rtl vendor chip --jobs 8
python3 sim/rv32/frequency.py --profiles gate --half-periods 4000 3333 --delays 8100 --jobs 2
python3 sim/rv32/gpio_acceptance.py
```

独立回归逐拍检查 1/8/16/32 位参数、事件累计和同时读清、GPIO/PINMUX、复位和非法
行为；原版缺陷、三种错误实现负控、RTL/网表等价、原厂 N55 pad 四态对照均单独留证。
SoC 固件从实际 pad loopback 检查 `0xa5/0xa7`、GPIO 中断及 UART/timer 两种备用功能输出；
MMIO 测试再随机化访问并插入响应停顿。完整频率矩阵包括 RTL、原厂 SRAM、IO 包装的 100/120/125/150 MHz × 7/8.1 ns，
以及映射网表 125/150 MHz、8.1 ns，共 26 组正向与 3 组负向配置。

数字回归不能模拟亚稳态概率、外部线路负载或已布线 pad 延迟，不替代 CTS、SDF、
寄生、OCV、GPIO 电压/驱动强度及板级复用毛刺签核。
