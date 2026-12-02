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
- 当前尚未输出逐 CSR 的 RVFI 四元组；CSR/特权语义由 Spike、ACT4 和独立计数器
  scoreboard 验证。基础接口完成不等于全部特权行为已完成形式证明。

## 复现

从项目根目录执行。以下为首次生成流程；重建已有形式任务时，先归档整个
`build/rv32_core/rvfi_formal`，避免将旧报告和新配置混合。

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
python3 ip/rv32_core/rvfi/audit.py
```

Spike/ACT4 的工具与测试镜像先按上级核 README 构建。形式引擎使用本机
`${OSS_CAD_SUITE_BIN}` 的 Yosys、SBY、Boolector/BTORMC。
`formal_run.py` 默认四个并发进程，支持按 glob 选择检查、`--jobs` 和 `--report`。
对超时的 BMC 任务可用 `--engine 'btor btormc --checkall' --tag retry_combined`
或 `--engine 'abc bmc3' --tag retry_abc` 写入单独的配置和结果目录，并指定新的
`--report`。它们保持检查深度、性质与环境假设不变，保留原超时证据。
cover 禁止使用 `--checkall`：SBY 会将四项覆盖合成“任一项满足”，不能视为
四项全部覆盖；验收脚本也会拒绝这类缺少见证的 PASS。
生成器会重建其专属 `build/rv32_core/rvfi_formal/cores/ecos/checks`，不要在检查运行时重新生成。
包装与指令模型内容不变时保留已有文件，避免仿真和形式检查读取期间被重复截断写入。

仿真在同一程序上同时运行 Spike 或 ACT4 自检，以及独立 RVFI 指令模型断言。
检查整数/压缩/M 指令结果、源/目的寄存器、PC、访存、连续退休序号、异常和 handler 标记。
不属于该指令模型选集的 SYSTEM/FENCE 指令仍经过原有独立参考检查；它们不是
在此监视器中新增的 CSR 指令数学模型。

`core_rvfi` 的 100 项 Spike 和 `arch_rvfi` 的 160 次 ACT4 均通过；周期/退休数
与没有 RVFI 包装的原版本逐项一致。结果与输入哈希在各 profile 的 `results.json`。

## 固定参考及修正范围

riscv-formal 固定提交 `c992aa61fdfe0846c5ed90324c596202a1c69b76`。
原始 checkout 保持干净。`models.py` 在 build 中生成模型副本，并记录每个文件的
原始/生成 SHA256。70 个指令模型中只有 DIV、REM 的表达式做类型修正：
将有符号 `/`、`%` 放入独立 signed wire，避免外层 unsigned 三目表达式改变运算类型。
例如原模型 `1 / -1` 返回 0，`-1 % 2` 返回 1；正确结果均为 `0xffffffff`。

`model_test.py` 对八条 M 指令模型核对 1,010,832 项 C++ 64 位整数预期值，包含
8 位符号扩展输入域穷举、32 位边界、随机数、除零及溢出；同时确认原版能复现错误。
修正不修改待测 CPU、不屏蔽检查，也不启用 `RISCV_FORMAL_ALTOPS`。

## 形式边界与判定

配置包含 70 项指令检查及寄存器、PC 前向/后向、因果、唯一编号和四项总线一致性检查。
普通指令在第 20 周期检查、乘法在第 24 周期检查、除法在第 44 周期检查；
一致性检查边界为 24 周期。BMC 包含从 reset 可达的执行前缀，不代表无限深证明。
每条指令另有 cover 任务，必须产生目标指令及检查周期的成功退休见证，防止不可达导致空通过。
完整 Booth-Wallace/SRT 运算 RTL 保留在形式模型中。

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
动态错误和中断均不做固定限制；总线一致性检查另使用原版 checker 自身的符号地址/数据约束。
不对等待施加公平性上限，所以这里没有“每个请求必然完成”的活性承诺。

`run_results.json` 等报告逐项记录 PASS/FAIL/TIMEOUT、配置摘要与源摘要。
只有 PASS 且配置/来源仍匹配才是通过证据；TIMEOUT 不是证明，也不等同于找到设计错误。
`audit.py --allow-incomplete` 可以生成部分进度报告；不加此参数时，任一缺失或
未通过任务都会使验收失败。统一报告位于 `build/rv32_core/rvfi/acceptance.json`。
完整逐 CSR 接口、全核归纳证明以及物理签核仍待完成。

当前已验收：100 项 Spike、160 次 ACT4、62 项普通整数/压缩指令 BMC、
70 项指令覆盖，以及 6 项一致性 BMC。70 项覆盖各有四个原始模型回放见证。
尚未通过的形式项目是 8 条 M 指令结果断言、寄存器一致性、取指总线一致性
和取指错误一致性。它们不影响已经记录的仿真通过结果，但不能据此宣称整核
形式验收完成。统一报告会分别列出断言、覆盖、超时和被拒收的见证。
