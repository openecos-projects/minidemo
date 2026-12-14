# RVFI 验证接口

`rv32_rvfi.sv` 将核的原生提交记录转换为单通道 RVFI（XLEN=32、ILEN=32）。
`generate.py` 在 `build/rv32_core/rvfi/rv32_checked.sv` 生成包装顶层，保留原生
总线与 trace 端口，附加 RVFI 输出。它使用实际 `rtl/rv32_core.sv`，不替换运算单元。
这层观察接口不在量产 SoC filelist 中，因此不改变现有综合面积和时序路径。

## 语义

- `rvfi_order` 从 0 连续编号。原生中断边界事件不作为一条指令退休。
- 同步异常仍产生指令包；中断或同步异常处理程序的首条指令置 `rvfi_intr`。
- `rvfi_mode=3`、`rvfi_ixl=1`、`rvfi_halt=0`；压缩指令保留原始 16 位编码。
- 访存为四字节对齐地址，掩码/数据保持字节 lane，与 `RISCV_FORMAL_ALIGNED_MEM` 一致。
- `RISCV_FORMAL_MEM_FAULT` 扩展区分动态取指/数据访问错误。取指错误的指令编码为 0；
  数据错误不产生架构写入，故障字节掩码来自实际接受的总线请求。
- 形式总线包装附加两个 RVFI_BUS 通道，在请求接受时观察 I/D 访问。请求数据、
  响应数据和错误在该事务内匹配；响应最早在接受后的下一周期返回。
- 完整 CSR 四元组由 `csr_generate.py` 的附加包装 `rv32_csr_checked` 输出。
  基础 `rv32_checked` 保留原有接口与指令证明；附加包装单独验收，均不在量产 filelist 中。

## CSR 观测与验收

CSR 包装输出全部 76 组 `rvfi_csr_<name>_{rmask,wmask,rdata,wdata}`，对应 107 个
已实现地址，包括 29 个读零写忽略的 HPM 计数器及 29 个事件选择寄存器。
计数器四元组为 64 位，高低半字访问分别使用对应写掩码；其余 CSR 为 32 位。
CSR 读取值取实际 EX 采样，写后值来自实际 CSR 状态；普通计数自增放在指令之间，
不计为指令的 CSR 写入。MIP 的外部变化也不计为软件写入。同步异常记录 mstatus、
mepc、mcause、mtval 的隐式变化，MRET 记录 mstatus 变化。独立 IRQ 边界包不作为
指令退休，下一条指令观察中断进入后的状态。

生成器仅在 build 中增加观测端口和快照寄存器。删除这些新增声明、连接与逻辑，
并恢复模块名后，必须逐字节得到原 core/CSR 源文件。常量 CSR 观察值由实际读 mux
在对应地址展开，计数器直接观察完整状态；不会以参考模型替代 DUT 输出。

`csr_check.sv.in` 是独立退休监视器，只接收 RVFI、原生异常记录和 IRQ 边界记录，
不读取内部执行控制或 CSR 写数据。它验证六种 CSR 指令、WARL/写忽略规则、非法和
只读访问异常、异常返回、跨指令状态连续性及掩码。计数器本体的逐周期自增、禁止位、
半字写优先级与 IRQ/trap/return 由独立寄存器组模型另行无界证明。

```sh
python3 ip/rv32_core/rvfi/csr_run.py
python3 ip/rv32_core/rvfi/csr_stress.py
python3 ip/rv32_core/rvfi/csr_negative.py
python3 ip/rv32_core/rvfi/csr_bank_formal.py
python3 ip/rv32_core/rvfi/csr_pipeline.py
python3 ip/rv32_core/rvfi/csr_retirement.py
python3 ip/rv32_core/rvfi/csr_retirement_controls.py
python3 ip/rv32_core/rvfi/csr_audit.py
```

附加监视器下的 100 项 Spike 和 160 次 ACT4 均通过，周期和结果与原生核一致。
全地址专项程序在两种总线等待配置下分别检查 4096 个地址的读和写，覆盖全部
六种指令形式、读零写忽略、五个只读身份 CSR、计数器半字和进位边界；每轮
142,950 条指令包、45,054 条 CSR 指令、7,983 次预期异常和 MRET。
现有 Spike 中断用例另覆盖 125 次中断边界。四个观测错误副本分别破坏读采样时刻、
计数器半字掩码、隐式异常写和 WARL 写后值，均须被同一监视器捕获。

寄存器组观察/状态性质通过基例和归纳步骤，八份覆盖和一个计数器观测错误反例
经原始 BTOR 模型回放。整核 CSR 退休通过无界归纳：保留原监视器全部 470 条
断言，附加流水线、CSR 采样及参考状态关系，共 890 条性质。实际运算器、总线、
CSR 状态及全部指令保持原样；只假设初始复位与单时钟采样，后续复位、总线等待、
响应数据、错误和中断任意。76 组参考状态连接逐单元核对，未添加功能数据通路切点。

14 项覆盖包括六种指令、两个计数器的高低半字、非法访问、MRET、中断和复位后
执行。错误采样、WARL 位、禁用 MRET 状态恢复、错误 trap value 四个 RTL 副本
必须被原监视器捕获，全部见证经原始 BTOR 模型回放；结构审计还拒绝断言和连接
篡改。入口为 `csr_retirement_audit.py`，报告为 `retirement_acceptance.json`。

`build/rv32_core/rvfi_csr/acceptance.json` 汇总当前输入、二进制、生成副本、日志、
性质与原始见证。直接 24 周期 BMC 的超时记录保留，退休义务由上述实际核归纳证明
闭合；严格验收无需 `--allow-incomplete`。本证明针对 CSR 退休语义，完整特权认证
及其他指令的整核归纳范围仍须分别验收。

## 机器控制

机器控制另使用 `machine.py` 在实际核上证明 184 条性质，包括 CSR 流水辅助关系、
保存指令与译码控制的一致性、非法编码、异常优先级和原因/地址、访存故障退休、
中断使能/优先级及直接/向量入口、PC 对齐、FENCE 排序、FENCE.I 重定向与 WFI 空操作。
独立语义来自固定 RVFI 指令模型及 SYSTEM/FENCE 编码定义；重复译码只用于证明
流水寄存器关系，不取代独立语义检查。实际算术和 CSR 数据通路没有切点。
基例与归纳步骤均通过，结论不限于配置的六个展开周期。

```sh
python3 ip/rv32_core/rvfi/machine.py
python3 ip/rv32_core/rvfi/machine_controls.py
python3 ip/rv32_core/rvfi/machine_audit.py
```

验收另要求 23 项覆盖见证与六个实际 RTL 错误副本的反例完成原始 BTOR 回放。
错误副本分别破坏取指异常、ECALL 原因、load/store 访问故障原因、中断优先级、
向量步长与 FENCE.I 重定向。模型只有初始复位与单时钟采样两个 `assume`；
总线包装按一笔未完成请求匹配响应，响应值、错误、等待、中断和后续复位任意。
结果位于 `build/rv32_core/machine_formal/acceptance.json`；它不单独证明全部指令
的数学结果或外部存储活性，CSR 状态效果与 M 算术由各自证书检查。

## 复现

从项目根目录执行。以下为首次生成流程；重建已有形式任务时，先归档整个
`build/rv32_core/rvfi_formal`，避免将不同输入的报告混用。

```sh
python3 tools/bootstrap_rvfi.py
python3 ip/rv32_core/rvfi/model_test.py
python3 ip/rv32_core/rvfi/run.py
python3 ip/rv32_core/rvfi/formal_build.py
python3 ip/rv32_core/rvfi/formal_run.py 'insn_*' --jobs 12 --engine 'btor btormc --checkall' --tag retry_combined --report instructions_results.json
python3 ip/rv32_core/rvfi/formal_run.py 'cover_insn_*' --jobs 12 --report covers_results.json
python3 ip/rv32_core/rvfi/formal_run.py reg_ch0 'pc_*' causal_ch0 unique_ch0 'bus_*' --jobs 4 --report consistency_results.json
python3 ip/rv32_core/rvfi/formal_run.py bus_dmem_fault_ch0 --jobs 1 --engine 'abc bmc3' --tag retry_abc --timeout 300 --report dmem_fault_abc_results.json
python3 ip/rv32_core/rvfi/cover_witness.py
python3 ip/rv32_core/formal/register_flow.py
python3 ip/rv32_core/formal/imem_flow.py
python3 ip/rv32_core/rvfi/audit.py
```

Spike/ACT4 的工具与测试镜像先按上级核 README 构建。形式引擎使用环境变量
`OSS_CAD_SUITE_BIN` 的 Yosys、SBY、Boolector/BTORMC。
`formal_run.py` 默认四个并发进程，支持按 glob 选择检查、`--jobs` 和 `--report`。
对超时的 BMC 任务可用 `--engine 'btor btormc --checkall' --tag retry_combined`
或 `--engine 'abc bmc3' --tag retry_abc` 写入单独的配置和结果目录，并指定新的
`--report`。它们保持检查深度、性质与环境假设不变，保留超时证据。
cover 禁止使用 `--checkall`：SBY 会将四项覆盖合成“任一项满足”，不能视为
四项全部覆盖；验收脚本也会拒绝这类缺少见证的 PASS。
生成器会重建其专属 `build/rv32_core/rvfi_formal/cores/ecos/checks`，不要在检查运行时重新生成。
包装与指令模型内容不变时保留已有文件，避免仿真和形式检查读取期间被重复截断写入。

仿真在同一程序上同时运行 Spike 或 ACT4 自检，以及独立 RVFI 指令模型断言。
检查整数/压缩/M 指令结果、源/目的寄存器、PC、访存、连续退休序号、异常和 handler 标记。
不属于该指令模型选集的 SYSTEM/FENCE 指令仍经过原有独立参考检查；它们不是
在此监视器中新增的 CSR 指令数学模型。

`core_rvfi` 的 100 项 Spike 和 `arch_rvfi` 的 160 次 ACT4 均通过；周期/退休数
与不带 RVFI 监视器的配置逐项一致。结果与输入哈希在各 profile 的 `results.json`。

## 固定参考及修正范围

riscv-formal 固定提交 `c992aa61fdfe0846c5ed90324c596202a1c69b76`。
原始 checkout 保持干净。`models.py` 在 build 中生成模型副本，并记录每个文件的
原始/生成 SHA256。70 个指令模型中只有 DIV、REM 的表达式做类型修正：
将有符号 `/`、`%` 放入独立 signed wire，避免外层 unsigned 三目表达式改变运算类型。
例如原模型 `1 / -1` 返回 0，`-1 % 2` 返回 1；正确结果均为 `0xffffffff`。

`model_test.py` 对八条 M 指令模型核对 1,010,832 项 C++ 64 位整数预期值，包含
8 位符号扩展输入域穷举、32 位边界、随机数、除零及溢出；未修正模型作为必须失败的负向控制。
修正不修改待测 CPU、不屏蔽检查，也不启用 `RISCV_FORMAL_ALTOPS`。

## 形式边界与判定

配置包含 70 项指令检查及寄存器、PC 前向/后向、因果、唯一编号和四项总线一致性检查。
普通指令在第 20 周期检查、乘法在第 24 周期检查、除法在第 44 周期检查；
一致性检查边界为 24 周期。BMC 包含从 reset 可达的执行前缀，不代表无限深证明。
每条指令另有 cover 任务，必须产生目标指令及检查周期的成功退休见证，防止不可达导致空通过。
原有 BMC 模型保留完整 Booth-Wallace/SRT 运算 RTL。

`reg_ch0` 另由 `formal/register_flow.py` 保留上游检查器及第 24 周期检查点、
增加已证明的状态不变量后归纳通过。唯一的 `x_result` 驱动放宽为每周期任意值；
逐单元结构审计确认原状态、消费者和约束都保留，因此证明覆盖真实实现。
独立寄存器数据流任务允许任意后续复位并无界通过。12 项覆盖、四种 RTL 错误
反例以及两种结构审计错误对照均通过核验；该证据不证明乘除结果的数学正确性。
`audit.py` 每次调用独立审计器重新校验，并在保留超时记录的同时记入
`INDUCTIVE_ABSTRACTION_PASS`。详细性质、假设及复现见 `../formal/README.md`。

`bus_imem_ch0`、`bus_imem_fault_ch0` 同样保留原检查器、原假设和第 24 周期检查点，
在逐级取指数据/地址/错误不变量及同一个结果驱动抽象下归纳通过。
18 项可达覆盖、五种 RTL 错误反例和两种结构审计错误对照完成原始模型核验。
原错误检查器额外生成的数据通道取指覆盖在模型中恒假，独立核验并记录，不计入
覆盖通过数。`imem_audit.py` 每次重新核对全部源、配置、观察接线、性质和见证。

`audit.py` 对每项 cover 的四个原始 BTOR 见证执行 `btorsim -c` 回放，
核对覆盖性质编号、输入摘要与模型摘要，并确认故意破坏复位输入的见证会失败。
当前工具的 Yosys 见证映射把 `regs[1:31]` 记为 size=31，却遗漏起始下标，
导致合法的寄存器 31 初值被转换器当作越界。原始见证不改写、不丢弃，
全部按原 BTOR 状态转移模型核对。仅有 SBY 的 PASS 字样不足以通过该审计。

对四条除法/余数指令，`cover_witness.py` 还可构造具体输入序列：重复请求
`op x3,x0,x0`，搜索初始取指等待周期，再在原始、未修改的 BTOR 模型上分别
回放四个覆盖性质。它只赋值模型原有的自由输入/anyseq，时间 0 之后不覆写
CPU 状态转移，也不新增模型假设。这些见证证明第 44 周期存在正常退休，
不代表任意操作数的 SRT 正确性；对应 BMC 断言任务仍独立运行，超时仍保留。
证书为 `direct_cover_results.json`，审计核对模型、配置、初值、脚本和见证摘要。

环境仅建模合法的一笔未完成请求握手，指令/数据内容、地址、操作数、总线等待、
动态错误和中断均不做固定限制；总线一致性检查另使用上游 checker 自身的符号地址/数据约束。
不对等待施加公平性上限，所以这里没有“每个请求必然完成”的活性承诺。

`run_results.json` 等报告逐项记录 PASS/FAIL/TIMEOUT、配置摘要与源摘要。
只有 PASS 且配置/来源仍匹配才是通过证据；TIMEOUT 不是证明，也不等同于找到设计错误。
`audit.py --allow-incomplete` 可以生成部分进度报告；不加此参数时，任一缺失或
未通过任务都会使验收失败。统一报告位于 `build/rv32_core/rvfi/acceptance.json`。
逐 CSR 接口的独立验收见上文；全核归纳证明以及物理签核仍待完成。

当前已验收：100 项 Spike、160 次 ACT4、70/70 项指令义务（62 项普通整数/压缩
指令 BMC、八项 M 组合无界证明）、70 项指令覆盖，以及全部 9 项一致性检查
（6 项 BMC、3 项带结构审计的归纳证明）。
70 项指令覆盖各有四个原始模型回放见证。
八项 M 组合证明由 `../formal/m_extension_close.py` 重新验收实际 Booth/SRT 结果、
实际核退休归纳、规格实例化及上游 checker 消费关系，详情见 `../formal/README.md`。
`audit.py` 保留直接 BMC 的 TIMEOUT 证据，另添加 `COMPOSITIONAL_UNBOUNDED_PASS`；
`stock_m_bmc` 字段列出原始状态。本基础接口的指令/一致性义务全部通过，
逐 CSR 接口的整核退休义务由上述独立归纳证明闭合。
