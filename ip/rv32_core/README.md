# RV32 core

独立 RV32 处理器，已接入 SRAM、Flash、UART 和机器中断。物理签核尚未完成。

## 当前实现

- 五级单发射顺序流水线，32 个通用寄存器；RV32IMC + Zicsr + Zifencei。
- M 特权级、直接/向量异常入口、精确异常、MRET、三种机器中断。
- WFI 实现为允许的空操作，不停钟；无 U/S 模式、MMU、PMP。
- 两个独立 valid/ready 请求响应端口，各最多一个未响应请求；load-use 停顿，
  ALU 结果旁路，分支冲刷，FENCE.I 清除预取。
- 取指具有三个字的缓冲额度；请求 valid 根据寄存后的占用量生成，
  不经过消费端 ready 或重定向的组合逻辑。数据使用三项环形队列和独热读写指针，
  写入不依赖消费/冲刷控制；冲刷只清空有效元数据。旧路径请求及响应排空并丢弃。
- 提交事件用于 Spike 差分；中断事件单独标记。独立 RVFI 包装已提供基础提交、
  动态访问错误和总线接口；附加包装提供完整已实现 CSR 的 RVFI 四元组。

接口、异常和存储语义见 [SPEC.md](SPEC.md)。项目阶段见
[RV32_PLAN.md](../../docs/RV32_PLAN.md)。

## 复现

从项目根目录执行：

```sh
bash tools/build_spike.sh
make -C ip/rv32_core fetch-test align-test decompress-test muldiv-test csr-test core-test lint
python3 ip/rv32_core/eval/evaluate.py
python3 ip/rv32_core/eval/tune.py
python3 tools/bootstrap_archtest.py
bash tools/build_archtest.sh
make -C ip/rv32_core arch-test
make -C ip/rv32_core core-gate-test muldiv-gate-test fetch-gate-test
make -C ip/rv32_core csr-gate-test csr-formal csr-audit
python3 ip/rv32_core/formal/fetch_order.py
python3 ip/rv32_core/formal/fetch_audit.py
```

Spike 固定于 `7df94dc089650d157b48cfb2f6bf935166fc6124`，软件位于
`build/tools-src`，产物位于 `build/spike-build`。参考验收使用 GCC 11 构建模型，
RISC-V GCC 8.3 编译 RV32I 与 RV32IMC/ILP32 固件。参考模型配置 M-only，无 PMP。
`mcountinhibit` 的 CY/IR 可写掩码通过 Spike 自身 masked CSR 类型配置为 5；
此实现参数在参考模型默认未启用 Zicntr 时为 0。没有修改指令语义或绕过比较。
运行中的 mcycle 不与参考模型的“一条指令一周期”假设混淆；差分程序冻结后检查写入值。
独立 `csr-test` 按真实时钟核对 64 位 mcycle/minstret，覆盖 253,641 周期、
65 种进位边界、四种 inhibit 组合、写优先级、复位及随机读写。
同一整数模型计分板也在实际 CX55 映射 CSR 网表上通过，逐项结果一致。
`rv32_counter64` 默认按 8 位分段，保存低位全 1 的进位条件，隔离退休使能与
64 位进位链。写任一半部均抑制整次自增，未写半部保持原值；这与 `mtime` 写语义不同。
4/8/16 位分段配置通过独立 64 位算术模型的无界证明；完整 CSR 架构状态及输出
另对固定参考实现证明逐周期等价。20 份覆盖和两份故障反例均经原始模型回放。

测试包括随机指令/访存延迟、全部 RV32I 运算、控制转移、宽度与对齐、
总线错误、精确异常、六种 CSR 操作、trap handler/MRET、机器中断优先级、
直接/向量入口及带栈和全局数据的 C 程序。C 程序 CRC/签名由 Python 独立生成。
差分比较提交 PC、源寄存器、目的寄存器、访存副作用、异常原因/地址与下一 PC。
中断在核选择的精确边界注入参考模型，同时独立检查请求电平、使能和优先级。

形式验证从 `ip/rv32_core/formal` 执行，使用已配置的 OSS CAD Suite：

```sh
PATH="${OSS_CAD_SUITE_BIN}:$PATH" sby -f -d ../../../build/rv32_core/formal_add32 add32.sby
PATH="${OSS_CAD_SUITE_BIN}:$PATH" sby -f --prefix ../../../build/rv32_core/formal_fetch fetch.sby
```

加法器证明所有输入的数学等价性；取指 protocol 任务使用 PDR 证明协议性质，
sequence 任务做 12 步有界指令顺序/数据检查。独立 `fetch_order.py` 用环形参考
队列和 k-induction 无界证明 PC 顺序、任意响应数据/错误、背压、重定向与复位。
取指专项 RTL/映射网表各通过 160 万周期，含理想响应下每周期一个字的吞吐检查。
这些单元检查不是整颗 CPU 的形式证明。

[RVFI 验证接口](rvfi/README.md) 在实际核上叠加独立指令模型断言，
100 项 Spike 和 160 次 ACT4 均通过，结果及执行周期与原生接口逐项一致。
该目录还提供固定版本 riscv-formal 的有界指令/一致性检查、cover 见证回放和
输入摘要审计；直接 BMC 超时不会记为通过。逐 CSR 退休接口经过实际整核无界
归纳，其他指令的全核归纳及完整特权认证范围另列。

寄存器文件、两路源操作数、旁路、停顿与退休数据的一致性已无界归纳通过。
原版 RVFI `reg_ch0` 的第 24 周期检查也经归纳和结构审计通过；唯一计算结果
驱动放宽为任意值，不限定指令、操作数或总线等待。12 份覆盖和四个 RTL 错误
反例经原始模型回放，方法和适用范围见 `formal/README.md`。

取指数据与错误标记经过总线响应、取指队列、压缩拼接和流水线后的对应关系也已
归纳证明，保留原版 RVFI 两项总线检查的全部假设与检查点。18 项可达覆盖和
五种 RTL 错误反例完成回放；基础 RVFI 一致性义务共 9/9 通过。基础指令义务
70/70 闭合，其中八条 M 指令由实际运算器定理和退休组合无界证明验收。

## 机器 CSR 配置

| CSR | 行为 |
|---|---|
| mstatus | MIE/MPIE 可写，MPP 固定 M，其余未实现字段为 0 |
| misa | 固定 RV32IMC；CSR/FENCE.I 由 ISA 配置声明 |
| mie/mip | MEIP、MTIP、MSIP；mie 可写掩码 0x888，mip 由外部同步电平驱动 |
| mtvec | BASE 四字节对齐，支持 Direct/Vectored，保留 MODE 值映射为 Direct |
| mepc | 两字节对齐 |
| mcause/mtval/mscratch | 32 位 |
| mcycle/minstret、高半部 | 64 位；显式写入优先；异常不增加 minstret |
| mcountinhibit | CY/IR 可写，其他字段为 0 |
| mhpmevent3..31、mhpmcounter3..31 及计数器高半部 | 固定 0，写入忽略 |
| mstatush | 固定 0 |
| mcounteren | M-only 配置不实现，访问触发非法指令异常 |
| mvendorid/marchid/mhartid/mconfigptr | 固定 0 |
| mimpid | 固定 1 |

未列出的 CSR 非法；写只读 CSR 非法；CSRRS/CSRRC 源寄存器编码为 x0、
或立即数形式 uimm=0 时不写 CSR。
不声明 Zicntr/Zihpm，用户级 cycle/time/instret/hpmcounter 别名访问非法。
机器 CSR 定向测试覆盖全部 87 个未实现 HPM CSR 的六种更新操作及非法用户别名。

## 架构测试

固定 ACT4 提交 `ecaf47bdbbd0b68589e688b4e180f36169158798` 与 Sail 0.16。
80 个未修改的官方测试：I 39、M 8、Zca 26、Zicsr 6、Zifencei 1。
Sail 生成自检预期数据，在本核上运行无等待/随机等待两种配置，共 160 次通过。
独立 Spike 差分另有 100 项，包含机器异常、中断与 HPM CSR 检查。
相同的 160 次 ACT4 和 100 项 Spike 测试也在 CX55 映射网表上运行，
逐项核对 RTL/网表的输入镜像、总线等待种子、周期数和退休结果。
`core-gate-test` 先生成并验收 ACT4 网表，再用该网表运行 Spike 差分；
网表保留提交跟踪端口，性能评估网表则去掉这些仿真端口。
标准单元模型由实际映射 Liberty 导出，零延迟、无 SDF；功能检查不替代 STA。
测试结果绑定 RTL、验证平台和仿真二进制 SHA256；测试 ELF 逐个记录 SHA256。

机器模式另使用同一固定 ACT4 的 `Sm,Exceptions,InterruptsSm` 选集，配置为
仅 M 模式、特权规范 1.12。40 个 ELF 各运行两种等待配置，RTL、CX55 网表、
RVFI 包装三层各 80 次通过，周期和退休结果一致。30 个 ELF 含实际测试标签；
另 10 个因未实现 S/U 等特性而条件编译为空，在验收报告中单列，不计作有效用例。
共有 4,655 个编译测试标签；该数是静态清单，不代表逐标签执行覆盖率。

```sh
bash tools/build_privtest.sh
python3 ip/rv32_core/archtest/privileged.py run --profile arch
python3 ip/rv32_core/archtest/privileged.py run --profile arch_gate
python3 ip/rv32_core/archtest/privileged.py run --profile arch_rvfi
python3 ip/rv32_core/archtest/privileged.py audit
```

`Sm_mcsr_access-00` 和 `Sm_mcsr_walk-01` 验证本 M-only 配置下 `mcounteren`
不存在，访问产生非法指令异常。全地址 CSR 专项及独立状态模型也检查该行为。
选集结果保存在 `build/rv32_core/privileged/acceptance.json`。

`archtest/` 描述的是独立 CPU 测试平台，使用 16 MiB RAM、标准 CLINT 地址及
测试专用 tohost/console。它不代表实际 SoC 地址映射；实际 SoC 另有外设回归。
本次 ACT4 选集不构成完整机器特权级认证，也不能替代完整 ISA 形式证明。
二进制工具下载及依赖固定在 `tools/archtest_tools.json`；启动脚本只写入 `build/`。

## M/C 验证范围

压缩指令解码穷举全部 49,152 种 16 位编码，四组寄存器状态下对照 Spike
执行原编码和展开编码，核对合法性、寄存器、内存、异常和控制转移。
跨字组装独立随机测试 160 万周期，覆盖背压、错误、重定向与复位。
核级差分包括 RV32I/RV32IMC 的 O0/O2/Os C 程序和乘除边界值。

乘法器采用 Radix-4 Booth + Wallace 3:2 压缩树，最终快速进位加法。
除法器采用归一化 Radix-4 SRT，商位集合 {-2,-1,0,1,2}，全精度商位选择，
正负商流转换与最终余数/符号修正。RTL 和 CX55 映射单元各检查 810,820 次操作，
包括 8 位符号扩展输入域穷举、32 位边界与随机输入、输出背压及 797 次复位中断。
单元接受请求到结果 ready 的周期含接受沿：乘法 4，除法 1–22；
处理器发射/退休和数据依赖另有开销。时序和单元测试不是完整 ISA 认证。

[算术形式检查](formal/README.md) 另以 PDR 和 k-induction 证明乘法器恰好 4 沿响应、
除法器精确 1/4/22 沿响应，包含复位中止、除零结果和任意输出背压。
11 份原始 cover 见证经过实际 BTOR 模型回放，另有三类延迟的定向见证与负向检查。
完整乘积、商、余数结果另有实际 RTL 的组合无界证明，包含零除与符号溢出。

完整 CSR RVFI 包装提供 76 组四元组，并使用独立退休监视器运行同一套 Spike/ACT4。
4096 地址读写专项回归、寄存器组和实际整核 CSR 退休无界证明及错误注入分别审计，见
[RVFI 说明](rvfi/README.md)。包装只用于验证，不进入生产 RTL filelist；
CSR 数据包接口完成不等于整核特权行为已经完成形式认证。

32/36 位加法器使用四位局部分组和组间平衡前缀，保留前缀节点以约束 Yosys 的
逻辑映射结构。Verilator 的 `split_var` 标注只拆分仿真调度对象，不改变运算。
32/36/64 位加法的全输入等价证明与归一化 SRT 单步证明统一由
`python3 ip/rv32_core/formal/datapath.py` 运行，并以 `datapath_audit.py` 审计。
五个商位覆盖及断开低段进位的错误副本反例均在原始 BTOR 模型上回放。
Booth-Wallace 另通过十项实际 RTL 分层证明，涵盖重编码、补偿行、六层压缩、
最终加法与流水数据传递；七份覆盖和四个错误对照均回放通过。复现与数学论证见
[形式验证说明](formal/README.md)。
SRT 除法另有五组实际 RTL 分层证明，覆盖归一化、迭代不变量、商余数修正与
符号输出；七条整数引理补充数学连接。11 份覆盖和七个错误对照均验收通过，
RTL 与整数论证的边界同样在形式验证说明中列明。

整核 M 接入另有 69 条无界归纳断言：实际 Booth/SRT 请求、操作数锁存、符号
与结果选择、流水保持、退休写回以及复位取消均核验；没有替换运算器或截断
结果。14 项覆盖、六种 RTL 错误反例和两个结构审计对照经过回放与核验，入口
为 `formal/m_transport.py` / `m_transport_audit.py`。`formal/m_extension_close.py`
将实际运算器结果、上述接入关系、退休归纳与固定版本 RVFI 指令模型连接，
闭合全部八条 M 指令义务；无未证明的局部算术前提。

机器控制在实际整核上另有 184 条无界归纳性质，验证异常优先级、访存故障退休、
中断使能/优先级及直接/向量入口、PC 对齐与 FENCE/FENCE.I/WFI 行为。
独立指令模型、辅助不变量及错误注入的范围见 [RVFI 说明](rvfi/README.md)。

## 性能报告边界

`eval/core_synth.sv` 只保留功能端口，去除提交跟踪的仿真开销。
Yosys 与 OpenSTA 使用 CX55 标准单元及固定 0.50/0.10 ns IO 延迟、
0.10/0.05 ns setup/hold uncertainty 和 15 fF 输出负载。
报告包含全部七个可用标准单元角、setup/hold、转换时间违例和常量端点提示。
setup 推导周期只用于开发比较；有违例时不能称为可达签核频率。
`eval/tune.py` 对独立核映射的关键门进行驱动选择，要求引脚兼容、保持所有连接，
并使用实际 Liberty 证明所有变更门的布尔等价。最终网表位于
`build/rv32_core/tuned/accepted/netlist.v`，来源、库与结果摘要位于同目录上级 `results.json`。
当前该网表七角最差推导周期 4.9610 ns（约 201.6 MHz）、最小 hold slack +0.0284 ns，
转换时间违例为零。逻辑面积 63,208.60 µm²，29,527 个标准单元；不含 SRAM/IO。
该流程不改变 RTL、流水线延迟或程序周期数；原始映射仍在 `eval` 目录。
搜索在候选关键门中已没有超过 5 ps 且满足约束的改善，这是本次局部搜索的终点，
不代表架构、布局和整个驱动组合空间已经达到全局极限。
当前独立核最慢路径从 SRT 的除数寄存器到商位选择阈值寄存器，经过初始化阈值计算；
SoC 的 SPI 引脚时序、复位分发和存储接口也需要单独评估。继续提频须同时衡量新增流水级与真实程序周期数。
CPU/SRAM 联合 STA 和 IO 电气负载评估见项目后端说明；
实际 CTS、SPEF、OCV、DFT/物理签核仍须完成。

SRT 单步 `formal/srt_step.sby` 使用 Z3 证明：对全部归一化除数、满足
`|2R| <= D` 的余数和全部两位输入，商位属于合法集合、递推等式成立且
下一轮余数保持范围。证明通过不等于整个除法器/CPU 的完整形式证明。
