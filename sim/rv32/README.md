# RV32 SoC 验证

> WDG/复位管理的配置与检查范围见 [集成说明](../../docs/WDG_INTEGRATION.md)。


从项目根目录执行：

```sh
make rv32-build-test
make rv32-test rv32-lint rv32-vendor-test rv32-chip-test
make rv32-timer-test rv32-timer-gate-test rv32-peripheral-formal
make rv32-peripheral-audit
make rv32-flash-test rv32-flash-formal rv32-flash-audit
python3 sim/rv32/soc_synth.py
python3 sim/rv32/soc_close.py
python3 sim/rv32/soc_gate.py
python3 sim/rv32/chip_synth.py
python3 sim/rv32/chip_close.py
python3 sim/rv32/chip_sweep.py
python3 sim/rv32/frequency.py
python3 sim/rv32/frequency.py --profiles gate --half-periods 4000 3333 --delays 8100 --jobs 2
python3 sim/rv32/frequency_audit.py
```

RTL、原厂 SRAM 和芯片仿真器通过 `build.py` 核对递归 filelist、引用头文件、
模型、构建文件、命令参数及工具可执行文件摘要。匹配时复用二进制；不匹配时在新目录
完整编译，编译成功且输入未变化后才更新二进制及其 `.manifest.json`。
Verilator 子 Make 显式使用清单中的 CXX 和 LINK。命令行 -MAKEFLAGS 优先，其次是环境变量，
默认用 g++ 编译并用同一驱动链接。失败构建会撤销清单，频率回归拒绝未绑定当前输入的仿真器。
`rv32-build-test` 检查依赖、参数、工具、产物篡改、新增引用和失败后恢复。
清单记录本机工具路径，因此应在目标机器重建，不能复制二进制后沿用验收。

SoC 回归检查真实 Flash 引脚事务、SRAM 字节数据、八条 M 指令、定时器/软件中断、
I²C 读写/重复起始/延展/PLIC 外部中断、UART 接收中断和退出。Flash 模型分别使用 6/7 ns 响应时间。`rv32-vendor-test`
使用原厂 SRAM 时序模型；`rv32-chip-test` 加入十九个 N55 IO Cell 的功能适配器。
`soc_gate.py` 使用实际 CX55 映射网表、同库标准单元逻辑模型和原厂 SRAM 模型，
标准单元及互连不回标 SDF；功能仿真与 STA 分开验收。
`soc_gate.py --build-only` 生成网表仿真二进制及输入摘要，`--test-only` 核对该摘要后
并行执行基础用例；不带参数时依次完成构建和测试。频率矩阵复用该构建摘要，
可在构建完成后与基础用例同时运行，两个测试各自产生验收记录。
测试台在首个时钟沿之前、时钟保持低电平时显式驱动复位的 0→1 跳变，
随后保持十二拍；芯片包装的复位再经过两拍同步释放。断言从有效复位后正常检查。

## 频率与外部通信

仿真入口支持 `flash.bin [tclqv_ps [half_period_ps [uart_bit_cycles]]]`，
默认保持 SYS 100 MHz、UART 除数 54。主机发送与接收的 UART 位时长可独立指定。
`frequency.py` 为每个主频编译最接近 115200 baud 的 UART 除数，主机则直接按
115200 baud 和实际仿真周期计算位时长，避免仅以相同除数掩盖频率配置错误。
同一频率的固件只编译一次并以输入/ELF/镜像摘要保存，后续仿真配置复用该产物。
输入变化时先归档 `build/rv32_soc/frequency` 再重跑，报告必须与固件摘要匹配。

| SYS（约） | SPI（约） | 固件 UART 除数 | 实际 baud |
|---|---|---:|---:|
| 100 MHz | 50 MHz | 54 | 115741 |
| 120 MHz | 60 MHz | 65 | 115375 |
| 125 MHz | 62.5 MHz | 68 | 114890 |
| 150 MHz | 75 MHz | 81 | 115752 |

完整频率矩阵要求 RTL、原厂 SRAM 和 IO 功能包装各验证四个频率、两种外部响应延迟，共 24 项。
SYS 半周期分别为 5000/4167/4000/3333 ps（约 100/120/125/150 MHz），
SPI 为 SYS/2；外部 Flash 延迟为 7 ns 和 8.1 ns。使用原厂 SRAM 的映射网表
另在约 125/150 MHz、8.1 ns 下回归，合计 26 项正向配置。IO 适配器和标准单元不包含 pad/互连的传播延迟，
因此 8.1 ns 只代表外部响应预算，pad 延迟必须由芯片 STA 单独检查。
全部程序执行启动搬运、SRAM、M 指令、中断、Timer/PWM 捕获回环、GPIO/PINMUX、I²C 和 UART 收发/退出自检。
PLIC 专项入口要求 100/125 MHz 的 16 组配置；完整矩阵与专项结果分别核对，
不能用专项 PASS 代替 26 项完整频率验收。

三项负向测试要求过快 SCK、UART 时钟配置不匹配和超过采样窗口的 Flash 延迟
均被检测。`frequency_audit.py` 核对源、镜像、日志、网表和配置摘要，比较 RTL/
原厂模型/网表的逐项周期和事务统计；芯片包装仅多两拍复位释放延迟。
结果位于 `build/rv32_soc/frequency`；包外 TT 扫描独立位于 `build/rv32_chip/frequency`。
125 MHz 是开发目标，150 MHz 是探索配置；两者均须在物理实现后重新签核。
默认仿真为 100 MHz；实际运行其他主频时，必须同时选择相应固件 UART 除数。
超过采样窗口的负向 Flash 延迟为 25 ns（100 MHz 下有效窗口为 20 ns）。

## Flash 采样与验收

RV32 filelist 使用 `ip/spi_fast/rtl/spi_flash.v`，协议为只读 `0x0b` 连续读取。
有效 MISO 样本在前一 SCK 下降沿之后两个 SYS 周期的下降沿取得，随后上升沿组装；
中间无效样本不会进入数据路径。有效边沿间隔和无效样本不影响输出已通过归纳证明。
SDC 以此为依据设置采样例外，外部响应预算固定为 8.1 ns。

独立原厂 N25Q 回归有 37 组配置，含真实 CX55 映射网表、逐状态/相位/宽度复位扫查
以及 6 组负向检测对照；共完成 118,991 次读取和 31,488 次复位注入。
另有 8 组独立引脚模型配置，覆盖早/晚数据的 4,160 次读取。
验收脚本重新核对实际 gate 编译输入和全部证据摘要，回放两个覆盖见证及错误相位反例。
详细范围见 [Flash IP](../../ip/spi_fast/README.md)。频率矩阵总验收同时要求此项验收通过。

## 机器定时器

`rtl/rv32_mtime.sv` 每个时钟自增，默认分段宽度为 8；已验证配置为 4、8、16。
各段之间保存下一拍所需进位，不增加计数或中断的延迟。复位清零。
软件写入覆盖相应 32 位半部，未写半部仍接收本拍原值产生的进位；响应返回写入前值。
`mtimecmp` 与 `msip` 接口以及定时器中断的组合比较语义保持固定。

`timer_test.py` 在实际外设模块上使用独立整数模型核对逐周期读写响应、错误、
请求/响应背压、计数、比较中断及软件中断。包含全部 64 个进位边界和 250,000
周期随机总线输入，随机期间允许复位中止事务、响应等待期间改变请求、非法地址、
取指访问和错误字节掩码。相同测试分别运行 RTL 和 CX55 映射网表，结果应一致。
构建及运行证据绑定源文件、测试程序、库、逻辑模型和仿真二进制摘要。

`timer_formal.py` 对三个分段配置证明与独立 64 位自增/半字写模型逐周期等价。
四步归纳的基例和归纳步均通过，结论不限于四个周期。除初始复位外，写入、写数据、
复位均不受限；包括高低半部同时写入。进位寄存器与计数值的关系作为断言一起证明。
每个配置有五项覆盖：完整回卷、低半部边界写、高半部边界写、同时写和非零时复位；
全部原始 BTOR 见证回放。故意删除段间进位的副本必须产生可回放的 BMC 反例。

## 外设集成等价性

`peripheral_formal.py` 使用独立保存的未分段参考实现，检查实际外设状态机、完整
计数器/比较值、请求就绪、响应有效、有效响应数据/错误及两个机器中断的逐周期等价。
响应无效时的数据不属于总线契约；接受请求时预清零以缩短译码到读数据寄存器的路径。

UART、Flash、I²C、PLIC、GPIO、Timer、PWM 和 WDG 的实例及引脚连接要求逐字一致，然后仅将它们的返回信号替换为共享
自由输入，并证明送入它们的全部 APB 控制、地址与数据相同。因此检查不限制外设
返回数据、错误或等待时间。它不单独证明这些外设的内部实现；那些 IP 的模型回归
以及实际整机回归仍需执行。除初始复位外，不对请求地址、数据和总线背压作假设。
参考实现的未分段定时器保持原样，两侧增加相同外设接入；它只用于验证，
不进入任何综合 filelist。各 IP 独立验证和实际 MMIO 计分板补充此抽象的边界。

该任务使用 k-induction 证明，并通过四个原始模型见证确认合法/非法响应、两种中断
同时有效及持续响应背压均可达。输出在 `build/rv32_soc/peripheral_formal`；
计数器证明和 RTL/网表单元回归分别位于 `timer_formal`、`timer_test`、`timer_gate`。
统一审计重新核对源文件、生成模型、证明配置、仿真二进制和 RTL/网表结果，
回放全部 19 份覆盖见证及进位错误反例，输出 `peripheral_acceptance.json`。

实际宏/IO 的多角约束与物理签核边界见 [后端说明](../../backend/rv32/README.md)。

## 验收汇总

完成核级、SoC 和频率矩阵回归后，从项目根目录执行：

```sh
python3 sim/rv32/acceptance.py
```

该入口核对实际源文件、网表、固件、日志与仿真二进制摘要，串联取指、CSR、
加法/SRT 单步数学、Booth-Wallace/SRT 分层性质、算术协议、外设、Flash、I²C、频率矩阵和
RVFI 和完整 CSR 四元组审计，并检查七角核级、五角内部 SoC 与配置内 IO 时序（当前为 TT）。
输出 `build/rv32_core/acceptance.json`，包含面积、推导周期及尚未完成的形式任务。
当前验收要求全部已配置 RVFI 指令、一致性与 CSR 退休义务通过；超时不计为通过。
`--allow-incomplete-rvfi` 仅用于开发中的部分进度报告，不能作为发布验收。
`PASS_DEVELOPMENT` 只代表该开发检查范围，不代表完整特权认证或物理签核。

WDG 回归在正常外设自检前执行喂狗、超时重启和软件复位；每次从 Flash 启动，
检查冷复位/WDG/软件原因与 W1C。复位控制器的独立语义与验证见
[WDG](../../ip/wdg/README.md)，当前整机验收使用 `ip_acceptance.py --ip wdg`。
