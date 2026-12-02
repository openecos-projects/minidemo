# RV32 SoC 验证

从项目根目录执行：

```sh
make rv32-test rv32-lint rv32-vendor-test rv32-chip-test
make rv32-timer-test rv32-timer-gate-test rv32-peripheral-formal
make rv32-peripheral-audit
python3 sim/rv32/soc_synth.py
python3 sim/rv32/soc_close.py
python3 sim/rv32/soc_gate.py
python3 sim/rv32/chip_synth.py
python3 sim/rv32/chip_close.py
```

SoC 回归检查真实 Flash 引脚事务、SRAM 字节数据、八条 M 指令、定时器/软件中断、
UART 接收中断和退出。Flash 模型分别使用 6/7 ns 响应时间。`rv32-vendor-test`
使用原厂 SRAM 时序模型；`rv32-chip-test` 加入九个 N55 IO Cell 的功能适配器。
`soc_gate.py` 使用实际 CX55 映射网表、同库标准单元逻辑模型和原厂 SRAM 模型，
标准单元及互连不回标 SDF；功能仿真与 STA 分开验收。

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

UART 和 Flash 的实例及引脚连接要求逐字一致，然后仅将它们的返回信号替换为共享
自由输入，并证明送入它们的全部 APB 控制、地址与数据相同。因此检查不限制外设
返回数据、错误或等待时间。它不单独证明 UART/Flash 内部实现；那些 IP 的模型回归
以及实际整机回归仍需执行。除初始复位外，不对请求地址、数据和总线背压作假设。
参考实现仅用于验证，不进入任何综合 filelist。

该任务使用 k-induction 证明，并通过四个原始模型见证确认合法/非法响应、两种中断
同时有效及持续响应背压均可达。输出在 `build/rv32_soc/peripheral_formal`；
计数器证明和 RTL/网表单元回归分别位于 `timer_formal`、`timer_test`、`timer_gate`。
统一审计重新核对源文件、生成模型、证明配置、仿真二进制和 RTL/网表结果，
回放全部 19 份覆盖见证及进位错误反例，输出 `peripheral_acceptance.json`。

实际宏/IO 的多角约束与物理签核边界见 [后端说明](../../backend/rv32/README.md)。
