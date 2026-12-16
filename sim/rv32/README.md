# RV32 SoC 验证

RV32 芯片回归加载 CDG 功能适配器。综合、门级与 STA 使用 [9T/CDG 流程](../../backend/ics55_main/README.md)。
数字模型专项检查：`python3 sim/asic/cdg_check.py`；固定输出检查：`python3 sim/asic/fixed_output_check.py`。

> WDG/复位管理的配置与检查范围见 [集成说明](../../docs/WDG_INTEGRATION.md)。


从项目根目录执行：

```sh
make rv32-build-test
make rv32-test rv32-lint rv32-vendor-test rv32-chip-test
make rv32-timer-test rv32-timer-gate-test rv32-peripheral-formal
make rv32-peripheral-audit
make rv32-flash-test rv32-flash-formal rv32-flash-audit
python3 sim/rv32/frequency.py --profiles rtl vendor chip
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
使用原厂 SRAM 时序模型；`rv32-chip-test` 加入十九个 CDG IO Cell 的功能适配器。
9T 门级模型从综合使用的 Liberty 导出，SRAM 使用原厂定时模型；标准单元及互连不回标 SDF。
构建、运行和汇总入口见上述后端流程，功能仿真与 STA 分别验收。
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

RTL、原厂 SRAM 和 IO 功能包装的频率矩阵为四个频率、两种 Flash 响应延迟，共 24 项。
SYS 半周期分别为 5000/4167/4000/3333 ps，SPI 为 SYS/2；外部响应为 7 ns 和 8.1 ns。
IO 数字适配器不包含 pad 传播延迟，外部响应预算与芯片 IO 延迟须分别检查。
9T 门级程序回归的固定配置为 SYS 100 MHz、Flash 响应 6 ns 和 7 ns，结果见 [后端报告](../../backend/ics55_main/RESULTS.md)。
全部程序执行启动搬运、SRAM、M 指令、中断、Timer/PWM 捕获回环、GPIO/PINMUX、I²C 和 UART 收发/退出自检。
各功能配置须分别核对输入摘要、固件和模型，单项通过不能代替完整矩阵。

三项负向测试要求过快 SCK、UART 时钟配置不匹配和超过采样窗口的 Flash 延迟
均被检测。矩阵输出位于 `build/rv32_soc/frequency`，逐配置保存输入、镜像、日志、周期及事务统计。
芯片包装的复位释放增加两个 SYS 周期。9T/CDG 时序输出位于对应后端运行目录。
五个库角的主线验收频率为 100 MHz。125 MHz 和 150 MHz 仅有 TT 布线后探索结果。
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

实际宏/IO 的多角约束与物理签核边界见 [后端说明](../../backend/ics55_main/README.md)。

## 验收汇总

处理器性质分别执行 [核验证](../../ip/rv32_core/README.md)、
[RVFI](../../ip/rv32_core/rvfi/README.md) 和 [分层证明](../../ip/rv32_core/formal/README.md) 的审计入口。
外设按各 IP 契约完成独立模型、MMIO、等价和时序检查。完整性要求包括失败种子、负向控制和输入摘要。

9T/CDG 实现结果使用 `backend/ics55_main/summarize.py --run <name> --require-clean` 汇总，
运行顺序及依赖见 [后端说明](../../backend/ics55_main/README.md)。
[主线验收](../../docs/MAINLINE_VALIDATION.md)还要求 29 个 RTL 恢复场景、9 个指定
门级场景、五角 SPI 时钟路径重载和全程序逐半拍端口对比。物理签核边界见
[验收报告](../../backend/ics55_main/RESULTS.md)。

WDG 程序在外设自检前执行喂狗、超时重启和软件复位；每次由 ROM 校验并加载 Flash 镜像，
核对冷复位、WDG、软件原因及 W1C。Flash 在途复位检查见 [复位管理](../../docs/WDG_INTEGRATION.md)。
数字回归不覆盖模拟电气、OCV、完整 IO/PG 或 foundry DRC/LVS。

## ROM 与恢复验证

应用入口在 SRAM。`make rv32-test` 使用 `ip/bootrom/tools/image.py pack-elf`
生成包含布局边界和双 CRC 的 Flash 镜像；ROM 固件位于 `ip/bootrom/sw/`。
SYS 100 MHz 下执行恢复矩阵和 BSS 错误注入：

```sh
python3 ip/bootrom/sim/recovery_test.py
python3 ip/bootrom/sim/negative_bss.py
python3 sim/rv32/fabric_test.py
python3 sim/rv32/benchmark.py
```

恢复测试使用随机 SRAM 初态，检查有效/无效 Flash、GPIO 绑带、布局边界、
截断、超时、串口帧错误及整包排队重传。错误后等待 50 ms 接收静默再提示重传。`--gate <backend-run>/verification`
对 Liberty 单元和原厂定时 SRAM 运行同一协议；可用 `--cases` 选择场景，`--jobs 1..8` 设置独立仿真并发数。
恢复 UART 的 ROM 除数固定于编译时；正常 Flash 启动的频率矩阵由应用单独配置 UART。
