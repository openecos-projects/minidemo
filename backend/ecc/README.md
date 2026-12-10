# ECC 配置评估

当前按 [有限配置评估计划](EVALUATION_PLAN.md) 执行：七个增量 SoC 版本各保留一组基本配置和两组优化配置，复用已有确定结果，只补缺项。结果见 [配置矩阵](reports/evaluation_matrix.md)。本轮不再要求流片签核闭合，也不继续深入排查或修改工具；下文保留的签核能力、诊断入口与历史证据不构成本轮追加任务。

本目录是 ECC 独立工作流入口。源版本、PDK 和安装器固定在
[campaign.json](campaign.json)；原始日志、工作区和生成物放在 `build/ecc/`。
原 Yosys/OpenSTA/OpenROAD 流程和报告保留在原目录，不能作为 ECC 的通过证据。
ECC 自身调用的综合、实现和检查组件也必须记录版本；使用 ECC 不意味着其内部不再使用 Yosys 等工具。
当前结论、旧流程对比和仍缺少的签核证据见 [评估说明](reports/ASSESSMENT.md)。

## 范围

七个分支快照：master → I²C → PLIC → GPIO → Timer → PWM → WDG。
每个分支包含此前的 IP。更新后的 goal 纳入 `master`；最初 old_ip 发布标签仅作历史参考。
以已固定的各分支输入建立有限配置矩阵。
不能用缩减 SRAM、移除外设或仅实现处理器来代替指定分支的整机结果。

## 执行步骤

1. **输入审计与工具安装**：固定分支 SHA、PDK main SHA、大文件校验和、ECC 及组件版本。
   核对 RTL、时钟与例外、32 个 SRAM、IO、电源、物理视图和签核规则。
2. **接通 ECC**：生成可复现项目配置，验证前端、综合和宏链接。
   保留设计原有功能及存储容量；记录实际到达的阶段和失败。
3. **七分支基线**：相同工艺、约束和策略下运行，分别报告核心边界与整芯片边界。
4. **有限配置比较**：每分支选择两组优化配置，优先复用已完成的利用率、布局/宏通道、布线等试验。
   参数须被当前工具实际读取。每次记录效果、失败阶段和资源耗用；不靠放宽规则宣称通过。
   确认的 RTL/约束缺陷在所属分支修复，验证后沿后续分支传播，再重跑受影响结果。
5. **结果归档**：每分支三组记录具有明确终点和证据后，保存配置与结果矩阵。不要求继续闭合签核或导出流片包。
   所有本地提交可追溯，不推送。

## 结果语义

- **PASS**：对应检查确实执行，通过门限，输入和产物哈希完整。
- **FAIL**：执行完成且发现违例，列出数量、类型、设计边界及具体证据。
- **TOOL_LIMITATION**：工具不支持、崩溃或无法完成；不能转述为设计通过或设计必然错误。
- **MISSING_INPUT**：所需模型、规则、视图或外部约束缺失；明确尚未检查的内容。
- **NOT_RUN**：尚未执行。

`ecc signoff` 的 ready 状态须与实际检查覆盖对应，不能直接等同 foundry 签核。
整芯片验收需核对：功能/等价、约束完整性、setup/hold 与恢复移除、各有效 PVT/RC 角、
版图连通性/LVS、DRC/天线/密度、IO/ESD/电源及必要的可靠性检查。
缺少签核输入时给出明确缺口；不生成虚构模型，不关闭检查来制造 clean。

本次评估只使用仓库发布的数据：用户已确认没有仓库外的 PAD 使用说明、工艺
可靠性限值或封装供电资料。缺失项不再作为等待用户补充资料的前置条件；继续完成
可执行的实现和检查，并在最终矩阵中保留相应的 `MISSING_INPUT` 覆盖缺口。
此范围约定不降低签核门限，也不将 ECC 的测试数据当作真实工艺数据。

## 证据要求

每次运行绑定源 SHA/修改补丁、递归 filelist 与源哈希、顶层/参数、PDK SHA/资产校验和、
外加 SRAM/IO 视图、ECC/组件版本、约束/参数、命令/退出码、耗时/资源、各阶段产物和报告。
原快照与修正版分开；不同工具、PDK、顶层和 RC 方法的结果不作纯工具性能归因。

安装与输入审计见 [审计记录](reports/INPUT_AUDIT.md)。
工具问题与约束覆盖见 [工具记录](reports/TOOL_FINDINGS.md)，
CDG 迁移后的七分支数字回归见 [IO 迁移证据](reports/io_migration.json)。
已采集阶段状态见 [运行快照](reports/CAMPAIGN_STATUS.md)，由
`python3 backend/ecc/campaign_status.py` 刷新；快照会标注采集时间，并核对 Ongoing
工作区是否有对应的存活进程。遗留阶段状态不再直接标为正在运行。
七分支当前选定工作区的实际质量指标见 [当前进度](reports/current_progress.md)，由
`python3 backend/ecc/summarize_current_progress.py` 按
[明确选择](current_report_cases.json)采集。部分角报告只计为进度，原厂宏 DRC 必须
匹配选定填充版图的哈希；缺失数据不计为零。各参数试验的原生门限、原厂宏复查及
GDS 交付检查分别记录，不把不同物理候选拼成一份通过结果。
修正 SDC 后、采用相同初始策略的 [固定基线矩阵](reports/branch_results.md)
由 `python3 backend/ecc/summarize_results.py` 的默认选择生成，保留为历史对照，
不代表后续恢复和优化的当前状态。存在 Sizer 载入问题的更早基线保留在
[不完整约束基线](reports/baseline_partial_sdc_results.md)，不与上述结果混算。

## 运行入口

七分支修正 SDC 后的带 PAD 试验参数已保存在
[recipe.json](recipes/bonded_100/recipe.json)，包含各自固定源 SHA、全部 32 个宏位置、
PDN 和禁用单元表。它是已运行试验的复现输入，尚不是可签核推荐配置。

```sh
# SOURCE_CHECKOUT 必须是 recipe 对应分支 source_sha 的干净检出目录。
python3 backend/ecc/replay_bonded.py wdg --case replay-bonded-100 \
    --source "$SOURCE_CHECKOUT" --pdk "$PDK_ROOT" --ecc "$ECC_BIN" \
    --tool-python "$ECC_PYTHON" --tool-internal "$ECC_INTERNAL" --cpus 0-15
```

该入口校验源、PDK、ECC 二进制和参数资产，重新生成并校验宏阻挡视图，再执行
带 PAD 的完整流程；不会覆盖已有 case。`--prepare-only` 只生成输入，不能计为实现通过。
低层 `prepare.py` 仍用于独立的新参数试验：

```sh
# ECC 由官方 ecos-installer 安装；PDK_ROOT 指向固定 main 提交且已校验资产的检出目录。
python3 backend/ecc/prepare.py wdg --case core-contract-100 \
    --pdk "$PDK_ROOT" --frozen-sdc
python3 backend/ecc/run_case.py build/ecc/projects/wdg/core-contract-100 \
    --ecc "$ECC_BIN" --cpus 64-79
```

prepare 使用 `campaign.json` 的不可变源快照；`--source` 可指定已提交的修正版，
产物会记录实际 SHA。每次新参数使用新 case 名称，拒绝覆盖已存在的案例。
run 保存命令、退出状态、资源用量，随后调用 ECC 原生 report/signoff inspect/export；
最终结论必须审核证据，不能由退出码自动生成 tapeout PASS。

`--frozen-sdc` 使用有记录的完整 SDC 工作区适配；该模式与五字段模板案例分开。
整芯片还应使用 `--sizer-conservative-slew`：Sizer 的 OpenROAD 前端不接受原生
STA 支持的逐引脚 slew 命令，会中断后续 SDC。适配只对 Sizer 采用更严格的全设计
slew 优化目标，原生最终 STA 约束不变。组件正反检查和完整重跑范围见
[SDC 载入验证](reports/sizer_constraint_loading.json)。采集器单独列出 Sizer 日志
错误；没有观察到错误也不等于已经证明所有约束的语义覆盖。
已有运行使用 `--resume` 明确续跑，或通过 `fork_case.py` 从指定步骤创建参数实验，
避免批量调度覆盖已经执行的案例。`audit_geometry.py` 与 `audit_padframe.py` 是
补充证据审计，分别检查实例占地面积和 CDG 环的抽象连接，不替代 ECC 或 foundry 签核。
面积审计按实际 LEF 引脚区分带信号引脚的 CORE 单元与仅有电源/地引脚的填充、
tap 等单元；总实例数不能直接作为逻辑 cell 数。带信号引脚的分类仍包含 tie、
时钟 buffer 和其他物理优化插入的功能单元。

SRAM 接入实验使用 `--macro-placements` 指定经 CLK 轨道对齐的全部 32 个宏位置，
并通过 `--pg-access-lef` 指定经 GDS 覆盖检查的保守 M4 电源接入视图。原厂宏文件保持
不变，适配视图减少 PG 接入层，不删除原有阻挡；`restrict_pg_access.py` 的
`--block-removed-metal` 还将被移除的低层 PG 金属保留为额外阻挡，避免信号线
忽略真实金属。最终原厂 LEF 复查仍为必要条件。单宏正反对照及原厂 LEF 独立复查见
[宏接入验证](reports/macro_access_validation.json)；这些诊断不能代替分支整机评估。

`--io-core-pdn` 可冻结独立 JSON 中的 IO-to-core 连接策略、电源网格和层间连接，
用于记录供电参数实验；必须启用连接并对未连接端口报错。配置通过输入检查不表示
物理连接合格，仍须通过后续 PDN 连通检查、LVS 和 DRC。当前供电参数探索见
[工具记录](reports/TOOL_FINDINGS.md)。
`diagnostics/reserve_macro_edge_channel.py` 可为宏阵列预留右侧电源通道，保持宏
CLK 轨道对齐并检查宏间重叠；它只生成候选位置，必须重新运行后续流程。

带键合 PAD 的完整入口为：

```sh
# 先用 prepare.py 创建 boundary=chip 的独立候选，并冻结所需宏位置/PDN 参数。
python3 backend/ecc/run_bonded_case.py build/ecc/projects/wdg/chip-bonded-rail-100 \
    --ecc "$ECC_BIN" --cpus 64-79 \
    --tool-python "$ECC_PYTHON" --tool-internal "$ECC_INTERNAL"
```

该入口先停在 post_floorplan 检查 IO 电源连通，审计并插入物理 PAD，再在 `bonded`
工作区执行全部后续阶段及原厂宏 LEF DRC 复查；`full` 是保留的 floorplan 检查点。
若进程确实退出，可用同一入口加 `--resume-after-interruption` 恢复已完成 PAD
接入的案例。恢复前验证源输入、交接日志及现有工作进程，并保存原记录和未完成阶段
的日志快照；ECC 从未完成阶段继续。不能仅凭日志停更重启仍活跃的进程。
`prepare.py --m2-rail-legalization` 记录原生 DreamPlace 的 M2 soft 避让选项。
工具公用参数 schema 未公开这两个字段，runner 通过有哈希记录的持久化输入设置；
没有修改工具二进制。必须审核新案例的实际 DRC/LVS/STA，不能仅凭配置视为通过。

已取得的微型 IO 环及完整内部 I2C SoC 的 DRC/LVS 证据见
[物理检查记录](reports/physical_validation.json)。它们的设计边界和剩余检查明确分开，
不代表其他分支通过。生成时钟的跨工具诊断单独放在 `build/ecc/diagnostics/`，
只用于定位 ECC 时序语义，不替代 ECC 分支验收。
`diagnostics/check_routed_sta.py` 对指定 ECC 工作区和 PVT/RC 角执行独立 STA，
默认绑定完全相同的网表、约束和寄生文件，记录命令错误与全部警告。该工具用于区分
时序语义差异和真实的 hold/DRV 问题，结果仍保存在 ECC 诊断目录中。
`--netlist-kind filler` 使用实际布线后网表。`--escape-spef-scalar` 仅用于显式选择
并核对为标量的网名转义诊断，生成独立 SPEF 副本，保持全部寄生数值及连接不变。
`--to-port` 指定待检查的芯片输出。整芯片的 per-pin slew 目标若被 OpenSTA
拒绝，可显式选择 `--omit-pin-slew-limit-for-path-diagnostic`，仅在隔离的约束
副本中省略已核对的这一条命令；此时结果只用于时序路径诊断，不能用于 DRV 验收。
生成时钟的输入和输出参考路径差异分别见
[输入诊断](reports/generated_input_latency.json)和[输出诊断](reports/generated_output_latency.json)。
`diagnostics/check_cdg_output_arcs.py` 使用 ECC 随附 Python 运行 CDG 条件弧、默认弧
及负载控制实验；其隔离的默认弧删除对照不进入任何实现或签核工作区。
六组结果见 [CDG 输出弧诊断](reports/cdg_output_arcs.json)。

`diagnostics/analyze_via_pg_spacing.py --def-file <DEF> --tech-lef <LEF>
--violations <violation_map.json> --output <新目录>` 将已报告的 MET2 间距框与
垂直 PG 轨、默认过孔包围逐条匹配。未匹配项保留；它不是新的 DRC 引擎。
运行 `python3 backend/ecc/diagnostics/test_via_pg_spacing.py` 检查错误坐标、
包围和供电条等负向控制。

`diagnostics/probe_pg_legalization.py --rail-margin-dbu 200` 是显式诊断适配：
只扩大导出给布局器的窄垂直 PG 轨避让矩形，记录修改前后全部矩形；实际 PG、
PDK 和规则不变。它不是 ECC 公用模板参数，不能与未经适配的默认流程混为一谈。
候选仍必须保持网络、固定实例和实际 PG 不变，并重跑原厂视图 DRC 及全部后续门限。

PDK 已发布的 Calibre DRC/LVS/天线规则与当前 ECC 原生检查的覆盖区别见
[签核覆盖审计](reports/signoff_coverage.json)。已发布但未执行的规则列为工具限制，
真实 EMIR、封装及缺失 PAD 文档列为缺失输入；二者均不算流片通过。

最终 GDS 还须运行 `audit_hardened_gds.py`，核对 DEF 实例数、位置、方向，以及
各 master 与冻结原厂 GDS 的逐层图形。固定 ECC 版本存在保留抽象金属的导出问题；
`diagnostics/restore_gds_masters.py` 仅在独立目录生成修正候选，原文件保留，
随后必须使用 `audit_hardened_gds.py --gds-file <候选>` 重新验证。
候选还须保持原生导出的非 master 图形和引用层级不变。两项正向复查及删除 PAD、
增加单元金属、移动 PAD、镜像单元、修改布线五项负向检查均已执行。
这些检查不等同于顶层 GDS 电气连通或工艺 DRC/LVS，结果见
[GDS 交付验证](reports/gds_delivery_validation.json)。

最终完整填充 I²C 版图的独立金属密度、网格资料及 tap/decap 保留情况见
[制造规则筛查](reports/manufacturing_screens.json)。几何读取使用 ECC 随附组件，
不并入旧后端结果，也不替代 ECC 原生检查或工艺 deck。

`diagnostics/reserve_macro_channels.py <project> --channel 12
--bounds 170 170 1416 1416 --output <新 placements.json>` 可生成独立的宏通道
实验参数。脚本保留原有分离轴顺序和时钟轨道余数，输出位置与审计文件；
不保证全局最优。必须建立新案例，从 floorplan 重建供电并执行完整流程，
不能将新位置直接写入已布线 DEF。实际对照见 [宏通道评估](reports/macro_channels.json)。

WDG 未填充组件的双版本原厂宏 DRC 与独立参考 LVS 已通过，完整填充流程仍需
重新验收，见 [WDG 局部修复](reports/wdg_physical_repair.json)。
`diagnostics/native_lvs_check.py` 要求独立提供修复前参考网表，同时检查实体差异、
信号及供电连通性；正反向验证见 [LVS 检查验证](reports/native_lvs_validation.json)。
该接口不提供器件级 foundry LVS，也不单独授予流片通过。

布线后 DRV 修正探索见 [单元替换实验](reports/drv_size_experiment.json)。该实验
单独调用 ECC 自带 Sizer 生成候选，审核连接及缺失寄生提示后，仅将单元替换重放到
布线前检查点，再合法化、布线并运行全部后续检查。原始输入和原综合网表保留；
修复命令退出成功不能代替最终 DRC/LVS/等价/多角时序验收。

`diagnostics/probe_pg_legalization.py` 在独立目录调用原版 DreamPlace，比较跳过、
强制 soft 和强制 hard 电源条避让。它通过 `frozen_modules.py` 读取 ECC 原封不动
的 PyInstaller 模块，需以 `--archive-reader` 指定独立安装的 PyInstaller 读取器。
该入口只生成候选；检查阶段定位和相同输入复现见
[电源条合法化诊断](reports/pg_legalization.json)。原厂宏复查脚本对声明的视图角色
核对冻结哈希，派生视图只能显式标为 `derived_diagnostic`，不计为原厂视图验收。
`diagnostics/prepare_pg_spacing_eco.py` 只接受已核对的 90/100 nm 电源边界间距问题，
生成一站点位移候选，拒绝移动固定单元或造成单元重叠。它属于外部 placement ECO，
须重新执行原生布线及后续检查，不能计为 ECC 自动修复。

功耗入口对大规模逐引脚 slew 集合的解析存在显著耗时，见
[规模诊断](reports/power_constraint_scaling.json)。
`diagnostics/check_native_slew_patterns.py` 用 ECC 随附 Python 在独立目录比较
原查询与导出的有效目标，检查实际 PLIC/WDG 网表中的集合完全一致。
`native_slew_patterns.py` 只改写已审核的这一条命令，过滤空匹配项；原生最终
门限、IO 预算和其他例外不变。`replay_power_patterns.py` 可在验证控制输入和真实目标集合后，只分叉重跑
power 及后续阶段，保留原实现和 STA 结论。PLIC/WDG 的该正式功耗阶段已完成，
签核导出仍被其余失败阻止；参见同一规模诊断报告。

长任务可交给本机用户级 systemd 管理，原始日志仍写入 `build/ecc/`。
应显式指定 Python 3.11 或更新版和工具 PATH；用户服务默认环境可能不同于终端。
恢复前检查 `/proc` 与工作区锁，不重复启动存活任务。当前作业记录见
[执行记录](reports/durable_execution.json)，服务状态不代表设计质量通过。

后续重任务统一通过 `run_limited.py` 启动。当前队列一次只运行一个重任务；
启动器的全局保护上限仍为两个任务，总内存硬上限 96 GiB，
单任务 48 GiB，分别在 80/40 GiB 开始回收节流；交换空间总计最多 4 GiB、
单任务 2 GiB。每个任务及子进程绑定至最多 16 个 CPU，STA 每次只运行一个角。
CPU 亲和性和角并发数不等于原生 STA 线程数：20261208 的默认 STA 配置为
128 线程。`sta_thread_budget.py` 可为新工作区生成 `STA.-thread_number` 字段，
保留其余配置；Timer 的 8 线程独立恢复已排队，尚未取得原生运行结果。
配置转发、版本源码及运行日志证据见 [原生线程预算](reports/sta_native_thread_budget.json)。
只有后续原生日志确认有效线程数、且全部 17 角覆盖完成，才可确认恢复执行。
主机没有向用户服务委托 CPU quota 控制器，因此只声称实际核对过的 CPU 亲和性，
内存与进程数限制则已核对内核 cgroup 文件。禁止启动脚本之外的并行重任务，
也不自动提高额度或重启失败任务。示例：

```sh
python3 backend/ecc/run_limited.py --name case-01 --cpus 0-15 \
  --output build/ecc/experiments/limited-case-01 -- \
  python3 backend/ecc/run_case.py build/ecc/projects/example \
  --workspace full --cpus 0-15
```

`--name` 和输出目录应为每次运行使用新名字；第三个并发任务会被拒绝。
中断原因、正反向检查和恢复输入见 [资源管理](reports/resource_management.json)。
任务的当前执行阶段及排队顺序以资源管理记录为准；调度器等待空位后逐项启动
独立恢复工作区，已启动的任务不因调度器交接而重启。
WDG 使用原生 `ecc run --only` 依次执行 STA、功耗、EMIR 和 harden，避免
STA 与功耗分析在一个任务中并行占用内存；原生失败门限仍有效。
轻量调度进程另限 128 MiB，并计入同一总内存上限。
服务被 systemd 回收后，仅在已核实启动且对应 cgroup 消失时判为终止；退出码
记为不可取得，不能把 systemd 的默认零值当作成功。查询失败不会释放队列位置。
这一判断的回归检查为 `python3 -m unittest discover -s backend/ecc -p test_queue_liveness.py`。
内存监控由 `memory_observation.py` 区分必需的内存统计与可选的 CPU/IO 统计。
主机未提供 `io.stat` 时，记录该项不可用并继续采集内存；必需字段缺失或无效时
保留采样错误，不以零值替代。回归检查为
`python3 -m unittest discover -s backend/ecc -p test_memory_observation.py`。
实际主机验证及观察器替换见 [内存采样检查](reports/memory_observation_20261210.json)。
队列中各项只执行一次；完成执行不等于设计验收通过，仍需审核各项实际产物。
证据归档按 1 MiB 分块计算哈希和核对内容。已有快照经逐字节核对后直接复用，
不重复写入大型临时副本；新快照在复制前后哈希一致时才原子发布。两次读取
不一致的源文件原地改写会被拒绝，原子替换则通过同一打开的文件描述符保留一致版本。完整性、并发
发布及 64 MiB 文件的内存回归可运行
`python3 -m unittest discover -s backend/ecc -p test_evidence_snapshot.py`。
新采集器归档较大的已完成产物时可调用
`bounded_evidence.bounded_ref(path, root=repo_root)`：默认每 1 MiB 读取，
临时文件累计待同步写入不超过 4 MiB，只同步自己的文件并对已处理范围给出缓存
释放建议。这不保证整个任务只用 4 MiB，也不修改正在执行的冻结流程。
完整性与同步边界检查可运行
`python3 -m unittest discover -s backend/ecc -p test_bounded_evidence.py`。
`diagnostics/import_route_geometry.py` 可将已审核的外部布线 ECO 导入独立填充版图，
要求原实例、逻辑端点、原供电几何及过孔定义一致，保留全部 filler 和供电端点。
导入成功仅表示几何转换通过，随后必须重跑物理、等价、RCX、时序及签核。

新整芯片参数实验可以在 `--sizer-conservative-slew` 基础上显式增加
`--native-pattern-slew`，使原生功耗/STA 使用经对照验证的目标表达式。
该开关写入输入清单，保存适配脚本哈希；不会重写既有案例。
完整约束下的 M2 pitch 24 µm 实验与旧约束实验分开记录在
[电源条诊断](reports/pg_legalization.json)。

布局优化阶段的 G 系列单元选择及普通单元替换对照见
[单元资格审计](reports/g_master_eligibility.json)。替换候选须通过完整等价、
布线和多角检查。`diagnostics/def_specialnets.py` 在比较不同 DEF writer 的产物时，
只归一化电源端点顺序和坐标 `*` 简写，仍逐项比较几何、层、宽度、过孔及属性；
实际设计对照和故意改动电源连线的负向检查已记录，不能用它代替 LVS。

原生 STA 的 RC 回退另由 `diagnostics/audit_rc_fallback.py` 清点：
传入 `--workspace` 和新的 `--output` 路径，优先读取全部并行角日志，串行模式则
读取 `sta.log`，保存逐弧告警和未识别行。结果是计算有效性审计，不是时序修正；
原生门限 pass 不能覆盖非保守回退。见 [RC 回退证据](reports/native_rc_fallback.json)。
布线修复预算与公开参数入口的边界见
[修复策略审计](reports/router_repair_policy.json)。
