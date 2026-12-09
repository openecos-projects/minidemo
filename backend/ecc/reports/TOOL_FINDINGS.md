# ECC 输入与工具问题记录

初始安装绑定[基线工具锁定](../toolchain.lock.json)中的 `v0.1.0-nightly.20261207`；
注明新版复测的条目另绑定[新版工具锁定](../toolchain.20261208.lock.json)中的
`v0.1.0-nightly.20261208`。各条目的原始运行证据决定具体适用版本。
以下为已观察到的事实；阶段成功不是整芯片签核结论。

## F01：完整 SDC 入口被拒绝

案例：`build/ecc/projects/wdg/core-baseline-100/attempts/1/`。
`ecc check` 通过，但工作区创建拒绝 `pdk.overrides.sdc` 指定的完整 SDC，
要求五个 TOML 字符串字段。随后尝试将原约束拆入该格式，原文件另外留存。
分类：工具输入格式限制，不能算作设计时序失败。

## F02：工具生成了自身 STA 不支持的命令

案例：`build/ecc/projects/wdg/core-five-field-100/full/06_placement_dreamplace/`。
综合、pre_floorplan、32 宏自动布局、post_floorplan 和 preplace 成功；
placement 原生 STA 报 `invalid command name "foreach_in_collection"`，
worker 随后报 `STA must be initialized before prepareTimingModel`。
该集合循环来自 ECC 自动生成的时钟限制代码，并非设计原 SDC。

尝试：`core-clock-input-100` 使用 `--generated-clock-in-io`，把完全相同的
`create_generated_clock` 命令移至 IO 字段开头，让 ECC 不生成该集合循环。
它保留 SPI 时钟、边沿和原约束，未改 ECC 二进制、未跳过 STA。
是否能贯通实现及实际约束覆盖仍待结果；此方案不自动消除下面 F03。

## F03：自动约束与源约束存在差异，尚不能签核

五字段输入的生成脚本还会增加 `VSYS`、默认 IO 延迟、输入到输出 4/3 周期例外，
并在用户命令后添加 slew、fanout 32 及通用 derate。
源设计使用 SYS/SPI_SCK 相关时钟、特定接口预算、fanout 16 和特定例外。
当前探索运行须注明这些差异；不能据其默认结果宣称满足原设计完整约束。
还观察到部分按寄存器实例名定位的同步器例外未匹配，需对照映射名称解析。

## F04：默认 EMIR 工艺为测试数据

运行配置明确指向 `config/ics55_synthetic.tech`。ECC 文档说明其电阻和 EM 限值
是合成测试数据。原版 main 提供 RC 提取 tech/captab，但这不等于提供 iEMIR 所需的
真实工艺/电迁移限值及封装供电模型。执行完成也只能验证工具与数据交接。
分类：真实 IR/EM 签核输入缺失，须单列，不能放行。

## F05：CDG 信号 IO 并非完整 padframe

PDK main 的 IO 手册要求 POC、电源/地 pad、键合 pad 和 ESD 布置。
逻辑迁移已在七个分支回归通过，见 `io_migration.json`；这不覆盖模拟迟滞、
上电保护、ESD 或电源物理连通性。后续需按实际 IO 手册完成物理集成。

WDG `chip-cdg-100` 已完成 post_floorplan：19 个 PDBSDU、4 个 PCORNER、
每种 PVDD1/PVSS1/PVDD2/PVSS2 各 19 个（下/右/上/左分别 5/5/5/4），
1 个 PVDDPOC。DEF 的 VDD/VSS/VDDD/VSSD/POC 分网保留，POC 无额外网格走线。
这些是实例/网络结构检查，尚不证明环形电源物理连续或键合 pad 完整。

## F06：大宏面积统计发生 uint32 乘法溢出

原版 `core-clock-input-100` 的 placement.db.json 将 32 个 SRAM 统计为
68,540.952384 µm²；真实 LEF 与 Liberty 都给出单宏 165.030 × 91.055 =
15,026.806650 µm²，合计 480,857.812800 µm²。

固定源码 `ecc-tools@b45271fbea77976aff2313aab86bc10badae15d2` 的
`IdbInstance.cpp:850` 等面积函数将两个 uint32 宽高相乘后才赋给 uint64。
以 1000 DBU/µm 计算，`(165030 * 91055) mod 2^32 = 2141904762`，
乘 32 并换算单位正好复现错误值。不能把原生汇总面积当作优化收益。

独立审计工具 `audit_geometry.py` 按 DEF 实例和 LEF 尺寸重新求和，并绑定输入哈希。
本次布局阶段 master 为 48,453 个实例、649,585.132800 µm²；WDG 为
55,865 个实例、680,700.292800 µm²，包含 32 个 SRAM 及已插入的物理单元。
两例 SRAM 两两包围框重叠为 0。此检查不是完整 DRC，面积也不是最终布线面积。
工具原报告保留不改写；源码摘录与复算记录在 `build/ecc/bootstrap/`、`build/ecc/geometry/`。

## F07：CTS 在 SRAM 时钟接入处无法建立 RC 路径

master 与 WDG `core-clock-input-100` 均完成 diff_sizing，CTS 构建了 SYS 树但报
`unified_opt_initial_checkpoint_unavailable`，没有发布合格 CTS 输出。
更深原因是 `clock_route_rc_tree_invalid` / `layered_assignment_unavailable`，
分别定位 SRAM bank 7、bank 4 的 CLK 接入点。默认 CTS 层为 M4/M5，宏 CLK
LEF 提供 M1/M2/M3 形状。当前不能据此认定 RTL 时钟逻辑错误。

WDG 已通过 ECC 原生 workspace fork 保留前序产物，在 `cts-layer23` 工作区尝试
M2/M3 与 0.1 ns 根输入 slew；master 另试 M3/M4。两者均在 SRAM CLK 复现同类失败，
日志确认所设 routing layer 被工具实际读取。完整约束下的 0.40/1-site 与
0.32/2-site 布局利用率/密度/留白也复现，不能归因于模板例外或单纯布局拥挤。
原始失败和各参数实验保留；fork 命令及哈希见相应项目 `experiments/` 和
`build/ecc/experiments/cts-layer23/`。

补充诊断 `build/ecc/diagnostics/sram-clock-m45/manual-macro` 只有一个同款 SRAM、
74 个 RTL 寄存器和一个 SYS 时钟，无 SPI、无 generated clock、无 false/multicycle
例外。指定宏位置后，它仍在 `memory/CLK` 重现同类 CTS 错误。默认自动宏放置还曾因
0.009 > 0.008 overflow 门限未收敛；该失败与后续手动放置结果分别保留。
这说明当前阻塞无需达到整机规模就会发生。宏 R90 方向也复现失败。

单宏 `aligned-macro` 实验将 R0 宏的 x 从 50.00 调整为 50.12 µm，已通过
CTS、合法化和时序优化并进入布线。其余宏视图、时钟、阻挡和检查保持原值。
宏 CLK 的 M2 引脚中心相对 x=80.780 µm，而轨道 offset=0.100、pitch=0.200 µm；
原位置使中心偏离竖向轨道 0.080 µm。源码 `FastSTAClockWireAccess.cc` 先按半线宽
收缩接入矩形，再选轨道和接入路径；原位置不能容纳合法 M2 轨道中心。
此实验支持宏引脚接入与轨道对齐是该微型案例的阻塞原因，不能提前推广为整机通过。

`diagnostics/align_macro_clocks.py` 从实际 LEF/DEF 计算最小平移，检查输入哈希、
宏数量和 R0 方向，生成独立的 `macro.placements` 参数。WDG 完整约束案例的
32 个宏均需 x 平移 −0.080 µm；已建立 `clk-track-aligned` 分叉，从宏放置重新运行
所有后续阶段。该完整 WDG 案例现已完成 CTS，消除了原 SRAM RC 接入错误。
原始失败保留，不改 PDK 引脚/阻挡、不屏蔽 RC 错误。

CTS 产物存在并不意味着达到优化目标：该例 5,756 个 SYS sink 的报告 skew 从
1.336319 ns 降为 1.071179 ns，仍大于 0.080 ns 目标；652 个新增时钟 buffer，
CTS 用时约 652.7 s。该阶段 checklist 只检查 DEF/Verilog 产物存在，显示 ready，
因此必须另外查看 `timing_quality.target_unmet_count` 以及最终布线时序。
`cts-input-slew100ps` 分叉显式设置 0.1 ns 根输入 slew；另一个完整 WDG 案例
`core-aligned-pg-m4-noicg-100` 保留原生全部 dont-use 项并增加 CKGT*，探索自动门控
映射对时钟树、面积和时序的影响。原始 RTL 和 PDK 未改变。
输入 slew 对照已完成 17 角 STA，setup 0.506 ns、hold −0.602 ns，hold 25 项、
transition 208 项、capacitance 27 项，与原始参数的最终报告相同，没有证明改善。

## F08：CDG 时钟输出 pad 的关闭回读弧进入 FastSTA 混合域分析

WDG `chip-cdg-100` 完成 diff_sizing，但 CTS 初始化报
`logic_ordering_stalled_on_mixed_domain_edges`，边为
`u_spi_sck_pad.u_PDBSDU/PAD -> u_spi_sck_pad.u_PDBSDU/C`。
真实映射网表的 IE 接 TIELO，且 Liberty 的 C 函数为 `PAD&IE`。
从网表追溯验证了 9 个固定方向 pad 共 18 个 IE/OE 引脚的 tie 值。

`chip-static-modes-100` 只显式声明这些 RTL 固定模式，保留所有有效数据弧和
GPIO/I2C 动态方向检查；实测仍在相同 PAD→C 边失败。固定版本的
`FastSTALogicAnalysis.cc` 在建立逻辑拓扑顺序时计入来自非逻辑时钟节点的入边，
但只将逻辑节点入队；该拓扑步骤未按固定模式过滤这条回读弧，因此不能靠
IE/OE case analysis 解除阻塞。公开 CTS 参数没有更换该分析后端的选项。
不能以删除 SPI 时钟或屏蔽整个 IO 时序作为修复。

单寄存器 `cdg-related-clock` 诊断在 C 直接悬空时通过 CTS；与 SoC 综合网表
对照发现，原通用 `tc_io_tri_pad` 包装在输出模式留下无负载的 `p2c` 网络，使
关闭的 C 端仍作为一个图节点存在。现有 `tc_io_out_pad` 已增加 CDG 固定输出实现，
五个输出实例改用该包装，C 在单元边界直接悬空；IE=0、OE=1、CMOS、8mA、
pull-off 保持原设置，GPIO/I2C 接收器不受影响。
该修正先落在 master，再传播至全部增量分支并核对祖先关系。七分支均通过两种模型
各 512 次四态检查、两项负向控制、原 CDG 回归及完整芯片程序回归，见
[fixed_output_validation.json](fixed_output_validation.json)。整芯片物理效果仍在验证；
保留 C 无负载网络的最小负向诊断为 `cdg-clock-dangling`。

## F09：单宏案例的 PDN 过孔侵入 SRAM cut 阻挡

`sram-clock-m45/aligned-macro` 通过布线、连通 LVS、布线后等价检查及 17 组
PVT/RC STA；STA 汇总 setup/hold、transition/capacitance/fanout 均为零违例。
但最终 DRC 为 588 条 `cut_short`，不是 DRC clean。它们均为 SRAM 电源过孔与
宏 OBS 的交叠；原厂 LEF 在宏范围内保留 VIA1/VIA2/VIA3 阻挡。原始报告的
`original_layer` 将这些 cut 项分别列在 MET1/MET2/MET3，不能直接当作布线金属短路分类。

`sram-pg-m4-aligned` 诊断使用保守的 PG 接入视图：只保留 VDD/VSS 已有的 M4
接入矩形，减少接入选择，所有 signal pin、宏尺寸及 OBS 文本保持原值。
原厂 LEF/GDS/Liberty 未修改。ECC 自带 KLayout 对 GDS 验证了保留的
364 个 VDD 和 357 个 VSS 矩形均被 M4 金属完全覆盖。最终检查须对布线结果使用
原厂 LEF，不能仅依据适配视图宣布通过。生成与审计脚本为
`diagnostics/restrict_pg_access.py`，产物和哈希位于 `build/ecc/derived_views/`。

该 M4 接入案例现已获得 ECC 原生 DRC=0、LVS=0、布线后等价通过，以及
17 组 PVT/RC 的 STA 通过（setup 最差 slack 6.764 ns，hold 0.120 ns）。
`native_drc_check.py` 从最终 DEF 独立重新加载**原厂完整 LEF**，仍为 0；
相同重载方式对未限制 PG 接入的对照案例准确复现 588 条 cut_short。
相关哈希与检查范围见 [macro_access_validation.json](macro_access_validation.json)。
这只证明该单宏诊断在上述原生检查范围内收敛；EMIR 仍缺真实输入，不能等同流片签核。
七分支的 `core-aligned-pg-m4-100` 使用同一适配原则分别重跑完整约束流程。

原厂视图复查是必要条件，不能从单宏或 I2C 通过推广至其他分支。Timer 案例
工作流 DRC=0，但重载原厂 LEF 后检出 2 条 MET3 spacing，都是 `net484__buffer`
靠近 SRAM VSS 金属。仅删除低层 PG 接入形状会让部分真实金属不再参与布线避让，
即使原有 OBS 未变也存在覆盖缺口。`--block-removed-metal` 在新适配视图中
将移除的 MET1/2/3 PG 形状保留为额外 OBS，每层 721 个矩形；所有原始 OBS、
signal pin 和 M4 PG 形状保持原值。新的 `sram-pg-m4-blocked-aligned` 已从头通过
DRC=0、LVS=0、布线后等价和 17 组时序角（setup 6.764 ns、hold 0.121 ns、
DRV 零违例）；最终 DEF 重载原厂 LEF 的 DRC 仍为 0。
这验证了单宏范围的输入修正。完整 Timer `core-pg-blocked-noicg-100` 随后也取得
原生 DRC=0、最终 DEF 重载原厂 LEF=0，包含全部 32 个 SRAM；其时序尚在检查。
其他完整 base/PLIC/WDG 候选仍在运行。
所有最终案例仍须使用原厂 LEF 复查。
同样的补强视图也已用于完整 WDG 芯片的 `chip-pg-blocked-noicg-100`。

WDG `core-aligned-pg-m4-noicg-100` 的工作流也出现 DRC=0、原厂视图复查=1
的差异：GPTimer 信号与 SRAM VSS 在 MET3 上短路。该候选被明确判为物理检查
不通过，不能将其低 CTS skew 与适配视图 DRC=0 组合为收敛结论。

## F10：默认整芯片 PDN 未连接 IO 电源环和核心网格

`cdg-related-clock/full` 的信号连通检查全部通过，但 LVS 质量门报告两组电源开路：
VDD、VSS 各有 112 个 IO 环端子与核心网格分离。该案例的原生 DRC 为 0，
布线后等价与 17 组时序角通过；这些结果不能抵消电源开路。
`lvs` 阶段显示 `Success`，而 `quality.lvs.clean` 为 `failed`，必须读取质量门。

该版本 `floorplan.pdn_generator.io_core_connect.enable` 默认 false。
实验 `io-core-connected` 显式启用连接并设置 `fail_on_unresolved=true`，
8 个目标端口中 6 个接通，右边 VDD 和左边 VSS 因 `FOREIGN_METAL_OR_OBS`
无法直连，post_floorplan 如实失败。固定版本的 `PGIOCoreConnectConfig`
只支持同层直连/直线桥接，不提供转弯或换层回退。
独立 `io-core-m3-m4` 实验增加 MET3 网格后，8 个端口全部连接，但布线后
LVS 检出短路，DRC 为 4,688（4,400 条 cut spacing、286 条 metal short、
2 条 min hole），因此未采用。原 MET1→MET4 跨层叠孔与新增 MET3 网格不能
直接组合。`io-core-m3-stack`、`io-core-m3-row-aligned` 将最低连接改为
MET1→MET3，均有一个 IO 端口未接通；调整 offset 的 `io-core-m3-offset1095`
接通全部 IO 端口，但原生检查拒绝 178 段未连接的 MET1 行电源轨。
`io-core-adjacent-layers` 增加 MET2 竖向网格并改为逐层过孔后，电源网本身
100% 连通，但出现 6 条信号与 MET2 电源条的 metal_short。
`io-core-m2-narrow` 将 MET2 电源条由 1.0 µm 缩至 0.3 µm，保留 18 µm pitch、
0.5 µm offset，其余参数不变，获得 DRC=0、LVS=0、布线后等价通过，
17 组时序角通过（最差 setup 8.254 ns、hold 0.211 ns，DRV 零违例）。
这仅是三个信号 IO 的微型芯片诊断，尚未包含键合 PAD 叠层；不据此证明完整 SoC
或真实 EM/IR 合格。WDG 的 `chip-pdn-m2-narrow-100` 已使用该参数开始验证。
所有供电实验保留 `fail_on_unresolved=true`。

完整 I2C 分支的内部 SoC `core-aligned-pg-m4-100/full` 也已达到原生 DRC=0、
LVS=0、布线后等价通过；最终 DEF 使用原厂完整 SRAM LEF 独立重载，DRC 仍为 0。
它含全部 32 个 SRAM，但没有 IO 环。17 组时序角现已完成：setup 最差 0.876 ns，
hold 最差 −0.069 ns，跨角 hold 8 项、transition 139 项、capacitance 37 项违例，
所以不能签核；MISO 路径还受 F12 的语义问题影响。上述物理与时序证据见
[physical_validation.json](physical_validation.json)。

完整 PWM `chip-pdn-noicg-100` 的右侧两个 VSS IO 未接通。将 M3 pitch 从
18 µm 改为 9 µm，或改为 8 µm 并缩窄到 0.3 µm，都没有消除这两个开路。
这两个 IO 正对靠近核心右边缘的 SRAM；`right-pg24` 仅改变宏位置，预留至少
24 µm 的右边通道，并向左传播必要的避让，共移动 10 个宏，保持 M2 CLK 轨道
对齐。原电源网格参数下 38 个目标 IO 端口全部接通，32 个宏的电源检查也通过。
`reserve_macro_edge_channel.py` 可逐字节复现该位置参数；完整布线、LVS/DRC
和时序仍需完成。这是布局通道改善的证据，不是 EM/IR 或整机签核通过。

七分支带 PAD 的 `chip-bonded-rail-100` 使用右侧 24 µm 通道。Timer 在严格
floorplan 检查中仍有左侧 `IO_POWER_vdd_left_1/VDD` 和
`IO_POWER_vss_left_1/VSS` 两个端口未接通；全部 64 个宏 PG 端口已接通。
独立候选 `chip-bonded-both-edge24-100` 再移动 4 个左侧宏，左右间隙分别至少
24.12/24.05 µm，独立检查确认无重叠、Y/方向不变、平移为整数 M2 pitch。
该候选重新运行完整流程；几何通道成立不提前等同电源连接通过。

该 Timer 双侧通道候选已通过严格 IO PG 检查：38 个目标端口接通，0 个未连接；
PAD 插入完成，整芯片后续实现继续运行。原先仅预留右通道的失败记录保留。

## F11：时序优化产物就绪不代表 hold 闭合

完整 WDG `core-contract-100/clk-track-aligned` 的 Sizer 两轮分别插入
1,897 和 22 个 hold buffer，最终估计 setup WNS 为 0.387 ns、hold WNS 为
−0.020 ns，报告 `Unable to repair all hold checks within margin`。
最差 hold 路径早期长期停留于 MISO 捕获端，随后改善；不能据早期日志判定死循环。
固定 Sizer 源码 `0103e5a9` 的 `runHoldOnly()` 确认包含两轮修复，期间合法化并
刷新 RC。最后仍有 hold 违例，但阶段 checklist 仅检查 DEF/Verilog 是否存在，
因此显示 ready。该案例继续布线，以最终寄生和完整多角 STA 判定是否收敛。

该完整 WDG 案例已完成布线，LVS=0、布线后等价通过，DRC 为 5,964 条
`cut_short`。它使用原始宏 PG 接入方式，与单宏已定位的问题同类。完整 17 角 STA
已经结束：setup 最差 0.506 ns、hold 最差 −0.602 ns，跨角汇总 hold 25 项、
transition 208 项、capacitance 27 项违例；不能把阶段 Success 当作时序通过。
MISO 的生成时钟语义问题见 F12，其他违例仍须单独检查。
使用保守 M4 PG 接入的 WDG 重跑在 CTS 中持续计算超过 1,800 s，
该工作进程在 1,824.8 s 被显式 SIGTERM 停止，以便分叉探索参数。
这不是工具自发崩溃或死锁结论，原日志及终止原因单独留存在
`core-aligned-pg-m4-100/experiments/cts-runtime-observation/`。
`cts-m23-slew100ps` 与 `cts-m45-slew100ps` 使用相同 0.1 ns 根输入 slew，
分别测试 M2/M3、M4/M5 时钟布线层；其他六分支原案例继续运行。
base、I2C、GPIO 的 M4 PG 案例随后分别在 30m27s、27m03s、32m21s 完成 CTS，
报告 skew 分别为 0.919225、0.854356、1.049453 ns，均未达到 0.08 ns 的目标。
这说明运行时间长与质量不达标需要分别记录，不能把前者直接归为死锁。
WDG `core-aligned-pg-m4-noicg-100` 在综合中排除自动门控单元，CTS 报告
5,444 个 sink、435 个 buffer、skew=0.043259 ns，达到 0.08 ns 目标，
耗时 42m15s；后续工作流 DRC/LVS 为 0，但原厂 SRAM 视图发现 1 个短路，见 F09；
完整 17 角 STA 已结束：setup 最差 1.005 ns，hold 最差 −0.324 ns，
hold 12 项、transition 77 项、capacitance 5 项。12 个负 hold 报告均为
MISO→miso_sample，受 F12 影响；电气违例仍须修复。该候选仍因原厂视图短路
和时序质量门失败而不合格。组合该策略与修正供电参数的
整芯片实验为 `chip-pdn-noicg-100`，不能把 CTS 达标提前当作布线后闭合。

`check_routed_sta.py` 对相同 ECC 布线比较网表、原厂库、SPEF 和完整 SDC 做了
独立交叉诊断，使用本地 OpenROAD `v2.0-17598-ga008522d8` 内的 OpenSTA。
MIN/−40°C/Cbest 的 Flash reset_pipe[2]→reset_pipe[3]，ECC hold 为
−0.019079778 ns，独立结果为 −0.019291790 ns；这条真实短路径需要物理修复。
MAX/125°C/Cbest 也复现 11 条 slew 和 3 条 capacitance 违例，涉及乘法器、
APB 返回数据和 GPTimer 驱动单元，不能归入 F12 的输入时钟语义问题。
运行无 Tcl 错误；39 条 SPEF 网名警告、48 条库/LEF 引脚警告和 1 条旧 LEF 语法
警告均保留，故此交叉诊断不替代完整签核。证据与输入哈希在
`build/ecc/diagnostics/wdg-routed-sta-recorded-{min,max}/`。库/LEF 警告涉及的
master 没有在此网表中实例化。

进一步读取实际 filler 网表，确认 `cpu.aligner.errors[0]`、`[1]` 是存在的
转义标量 wire，不能解释为缺失或被合并的别名。SPEF 的两个 NAME_MAP 项未转义
方括号；独立副本只为这两个标量名称补充转义后，39 条 SPEF 警告全部消失。
所有 NAME_MAP 以外内容和未选择的名称逐字节不变，RC 数值和连接不变。
`escape_spef_scalars.py` 必须核对网表标量声明；用真正 vector 的 bit 冒充标量的
负向输入会被拒绝。正式 MIN/MAX 诊断仍分别得到 hold −0.019291790/0.119003922 ns、
setup 4.272908211/1.986408472 ns，无 SPEF 或 Tcl 错误；库/LEF 的 49 条警告保留。
原 ECC 产物未修改，读入兼容诊断见 `wdg-routed-sta-scalar-{min,max}`。

## F12：生成时钟的 I/O 参考延迟缺少物理传播路径

完整 WDG 布线后 MAX/125°C/Cbest 的 MISO hold 路径，ECC 报告 SPI_SCK
launch network delay=0、SYS capture network delay=0.992401 ns、slack=−0.591544 ns。
使用同一 ECC 比较网表、同一组 Liberty、同一 SPEF/SDC 的 OpenSTA 2.0.17
独立诊断报告 SPI_SCK insertion=1.708264 ns、hold slack=1.146962 ns。
该诊断不是旧后端结果，位于 `build/ecc/diagnostics/wdg-postroute-opensta-crosscheck/`；
SPEF 对两个已合并 CPU error 别名存在未匹配警告，所以不能仅靠整机差异确定根因。

`check_generated_input_latency.py` 进一步构建两个触发器、五个时钟/反相单元的
相同小网表，去掉寄生命名因素，库和约束保持一致。理想时钟下两者 hold 都约为
−0.252045 ns；传播时钟下，OpenSTA 插入延迟 0.519340 ns、hold=0.089479 ns，
ECC 插入延迟仍为 0、hold=−0.429862 ns。二者 capture clock delay 约为
0.218893 ns，差异集中于输入参考时钟路径。该微型证据位于
`build/ecc/diagnostics/generated-input-latency-cell-only/`。

固定 ecc-tools 的 `StartpointInitializer::getInputDelayClockTime()` 在没有
`-reference_pin` 时只添加显式 source latency，并只对 ideal clock 添加 network
latency，未取生成时钟的物理源路径；设置 reference pin 时则会查询传播路径。
源码 Git blob `d132d6751f6968967f5ea162f3f7250506ad2149` 已验证。
显式 `-reference_pin` 指向输出端口或它的驱动单元输出的两个实验都被 ECC
拒绝为“不在指定时钟网络”，OpenSTA 的目标端口写法保持原结果。
因此目前没有通过验证的输入适配。原始失败和小网表保留在
`generated-input-explicit-reference/`、`generated-input-driver-reference/`。
不改变 Flash 外部预算，不以添加人工 latency 或 false path 消除违例。
在该问题解决前，相关 ECC 时序结果保留工具语义限制，不能作为整机 hold 签核。
哈希绑定的诊断摘要见 [generated_input_latency.json](generated_input_latency.json)。

输出方向也已用八单元小电路单独复现。MOSI 的理想时钟 setup，两者均为
4.109260 ns；传播时钟下，ECC 为 3.935744 ns，OpenSTA 为 4.502920 ns。
差值约 0.567176 ns 正是生成时钟经过分频寄存器和输出 buffer 的传播延迟，
ECC 的 capture network delay 仍为 0。相同实验的 output hold 则由 ECC 报
5.439090 ns、OpenSTA 报 4.871914 ns，所以该问题并非一律保守，不能豁免。

PLIC 的 `chip-fixed-output-pg-m4-100/full` 在 MAX/125°C/Cworst 下，ECC 的
MOSI setup 为 −3.559442 ns，输出参考时钟传播延迟为 0。独立诊断读同一
filler 网表、库和 RCX SPEF，报告 MOSI setup/hold 为 3.934554/5.534523 ns。
OpenSTA 不支持 SDC 中的 per-pin `set_max_transition`：原调用失败保留，
修正后的诊断只在隔离副本中注释这一条 slew 目标，保留全部时钟、IO 预算和
时序例外，因此该对照只用于路径到达/要求时间分析，不能用于 DRV 验收。
ECC 的该路径同时有 nonbounding RC 警告，PAD 弧延迟也存在差异；整机差值
不能全部归因于生成时钟。证据见 [generated_output_latency.json](generated_output_latency.json)。

## 键合 PAD 输入适配实验

几何提案增加 PAD 与所有 IO 实例的同层金属交叠检查。只允许接触目标信号引脚，
或对应的同名全局电源引脚。WDG 的 95 个 PAD、微型 CDG 的 19 个 PAD 均没有
目标接触区缺失、PAD 之间金属交叠、或目标引脚范围外的 PAD-to-IO 金属接触。
这不证明器件级连通、封装键合规则或 foundry DRC。

ECC `place_instance` 的 PAD 包围框重叠检查拒绝原厂 IO+PAD 叠放。诊断脚本
`insert_bondpads.py` 在独立工作区使用原生 `create_inst` 建立经过上述几何审计的
物理单元，并记录替换前后 DEF、工具、提案及脚本哈希；原始工作区保持不变。
19 个 PAD 已插入 `bonded-native-input`，从 preplace 重跑后续流程，DRC/LVS
检查保持开启。其源工作区 `io-core-m3-m4` 本来就有供电短路，因此该实验只能
用于验证物理 PAD 数据交接，不能作为供电修正的合格案例。
该实验 DRC/LVS 与原供电短路案例一致，但 LEC 无法识别
`PAD_P55_DUP_LINE_STAG_B`：原生 LEC 的物理单元分类未覆盖这个零引脚 CLASS PAD。
这是模型输入覆盖失败，不是功能不等价结论。
`bonded-clean-pdn` 在已通过供电检查的微型案例上插入 19 个 PAD，并添加由原厂
LEF 严格审计生成的零端口 Liberty 声明；有任何 PIN/PG_PIN 的单元均拒绝适配。
声明只有面积和禁用映射属性，没有虚构电气参数，功能 IO 仍使用原厂 Liberty。
该首个模型输入实验在 Sizer hold 阶段失败：模型仅进入 MIN 库，未进入其 max
库，触发 `STA-1112`。`bonded-physical-models` 补齐持久化 DB、PDK 和 STA
库列表后重新运行。物理网表、独立参考网表及 DRC/LVS 检查保持完整；没有将
PAD 伪装成 filler，也没有删掉物理网表中的 PAD 来绕过检查。

`bonded-physical-models` 的原生 LVS=0、布线后等价通过，17 角 setup/hold/DRV
通过（最差 8.196 ns/0.194 ns），说明零端口声明已被各阶段正确加载。
物理 DRC 仍有 2 条 MET2 spacing，分别为 `u_reset_pad_A`、`u_reset_pad_ST`
与 VSS 网格的距离不足，不能标为 clean；键合/ESD 覆盖缺口仍然保留。

`bonded-m2-offset06` 将 M2 网格 offset 从 0.5 改为 0.6 µm 后仍未收敛：
剩余 1 条 `u_reset_pad_A` 对 VSS 的 MET2 短路，不能只按违例数量减少视为改善。
冲突涉及 tie 单元引脚/接入过孔与电源条，后续试验启用 DreamPlace 内部
`m2_pg_rail_legalization_blockage_flag=1`、`m2_pg_rail_legalization_mode=hybrid_hard`。
这些字段未在 ECC 的 `place.*` CLI schema 中公开，使用有记录的工作区
`[params.dreamplace]` 输入适配，实际生成配置确认已经读取，工具二进制不变。
首例 `bonded-m2-hard` 被明确拒绝为需要 `detailed_place_flag=0`；独立分叉
`bonded-m2-hard-no-detail` 的参数应用又被拒绝为缺少 placement 阶段范围。
`fork_case.py --parameter-step placement` 记录并应用这一原生参数要求，
`bonded-m2-hard-placement` 通过 placement、CTS 和 legalization，但在 Sizer
timing_optimization 的内部 TIMING_DRIVEN_DP 失败：此模式强制 detailed placement，
与 hard 轨道避让不兼容。没有跳过该阶段或关闭错误检查。

`bonded-hard-then-soft` 在 timing_optimization 前切换到 soft，完成 DRC=0、LVS=0、
布线后等价及 17 角时序，setup/hold 最差 8.117/0.221 ns，DRV=0。
更简单的 `bonded-m2-soft` 从 placement 起全程使用 soft、保留默认 detailed placement，
也达到 DRC=0、LVS=0、等价和 17 角时序通过，最差 8.116/0.199 ns，DRV=0。
这是带 19 个键合 PAD 的微型案例；不能外推为整颗 SoC 或真实 EMIR 通过。

七分支 `chip-bonded-rail-100` 已冻结统一候选：100 MHz 完整 SDC、补强 SRAM
低层 PG 阻挡、24 µm 右侧宏电源通道、逐层 PDN、排除自动 CKGT 单元、M2 soft 避让。
`run_bonded_case.py` 先运行至 post_floorplan，检查严格 IO 电源连接，再在独立
工作区插入经过 GDS/LEF 几何审计的 PAD，执行剩余完整 ECC 流程并用原厂 SRAM
LEF 复查最终 DRC。运行记录和之前的无 PAD/其他参数案例分别保存。

## F13：harden 的原厂 GDS 合并保留了抽象金属

`audit_hardened_gds.py` 对 `bonded-m2-soft` 最终 GDS 核对了全部 12,241 个
实例和 32 类 master。实例计数一致，但 9 类 IO 的 MET1..MET4 drawing 层
与原厂 GDS 不同，差异均为额外金属，原厂图形没有缺失。比如 PFILL10 的
MET4 从原厂 24 个分离区域变为一个面积 1,195 µm² 的整块区域，比原厂多
385 µm²。这些是实际 drawing 层图形，不能当作不影响制造的边界标记。
单 SRAM 的 `sram-pg-m4-blocked-aligned` 也在 SRAM master 的四层金属上复现此问题。

固定版本 `gds_merge.py` 明确保留 `Master_*` 的原有抽象 shapes，再调用
`copy_tree` 加入原厂图形。原生 DRC/LVS 检查的是 DEF/LEF 数据库，发生在此
GDS 合并之前，因此零原生 DRC/LVS 没有覆盖这个导出错误。此前微型案例的
LEF 物理检查与时序通过结论仍限定于其检查范围；原生 GDS 交付判为失败。

`diagnostics/restore_gds_masters.py` 在独立 GDS 副本中用原厂图形替换有差异的
master，保留原生文件。它核对顶层引用和所有非 master 的直接图形/引用不变，
仅导出设计可达层级，避免替换后无引用的旧库辅助 cell 成为额外顶层。
微型带 PAD 案例的修正文件经独立重新读取，32 类 master 逐层 XOR 为零、
12,241 个实例与 DEF 相符；单 SRAM 修正文件的 37 类 master、3,206 个实例
也通过同样检查。进一步重新读取两个候选文件，全部实例的位置和方向与 DEF
一致；分别有 49、330 个设计可达的非 master cell，其序列化图形及引用与原生
导出一致。非零 LEF ORIGIN 或非网格坐标会显式拒绝，不静默近似。
故意删除 PAD、在单元内增加金属、将 PAD 移动 1 nm、镜像一个 TIELO、
增加电源布线图形的五项负向检查均被相应规则检出，原始文件保持不变。
这是**外部交付修正实验**，不是 ECC 原生 GDS 正确或全层 DRC/LVS 通过；
顶层 GDS 电气连通和工艺规则仍需另行检查。证据及输入/工具哈希见
[gds_delivery_validation.json](gds_delivery_validation.json)。七分支最终文件将接受同样检查。

完整填充、原生 DRC 为零的 I²C 候选也复现了此问题：591 种 master 中有
10 种 IO/SRAM 图形不一致。独立恢复后，207,627 个实例的位置和方向、所有
master 的逐层几何及非 master 布线保持检查通过；5 处供电绕行和 4 处补片
还单独做了局部几何比对及负向控制。导出使用隔离的组件入口，不修改正在运行
的正式工作区，也不把组件导出视作 harden/signoff 已通过。

## F14：CDG 条件输出弧启用时，默认慢弧仍控制最大延迟

`check_cdg_output_arcs.py` 使用一个 PDBSDU、两个 tie 单元和同一 SS/125°C
库做六组无布线诊断。5 pF 外部负载下，S0/S1/S2 分别为 000、110、111 时，
ECC 最大传播延迟都为 4.736104 ns；独立 OpenSTA 分别为 4.745643、2.986466、
2.708092 ns。ECC 最小延迟随模式变化。显式固定全部模式脚后，110 结果不变。

在隔离的诊断库副本中，仅移除 PDBSDU 的一条无 `when` 条件的 A→PAD 默认弧，
ECC 110 的最大延迟降为 2.976920 ns，OpenSTA 保持 2.986466 ns。
全部原厂库前后哈希相同，实施工作区未使用该诊断库。这将主要差异定位到默认弧
与已启用条件弧的选择语义；剩余约 9.5–11 ps 差异尚未归因。

5 pF 实验的负载低于 Liberty 首个表格点，所以另加了表格范围内的 20 pF 外部
负载控制：ECC/OpenSTA 仍分别为 9.383579/4.150565 ns，排除了表外插值作为
主要差异来源。这个问题在三个单元上复现，不能用它判断 SoC 规模上限。
当前 CDG PAD 的相关最大延迟保留工具语义限制；不修改发布库来取得签核通过。
完整输入、工具与结果见 [cdg_output_arcs.json](cdg_output_arcs.json)。

## F15：常规合法化检查通过仍可能遗留 MET2 电源条冲突

I²C 带键合 PAD 的整芯片候选在详细布线第 7 轮仍有 11,744 条违例而提前停止。
逐阶段用原生 DRC 和原厂 SRAM LEF 重载：placement 为 37 条，diff_sizing/CTS
各 8 条，legalization 为 9 条，而 timing_optimization 增至 106 条（88 short、
18 spacing）。后者换用保守 SRAM 视图仍为 106 条，说明该组布线前冲突不能
归因于两种宏视图的区别；也不能将这 106 条直接等同于最终布线的全部违例。

最后一轮 DreamPlace 日志确认 M2 soft 避让已启用，但因普通单元合法性检查
通过而跳过合法化。隔离调用同一发布版原生组件，保持 skip=1，得到与原流程
逐字节相同的 DEF 和相同的 106 条 DRC，验证了诊断入口。强制 soft 后为 14 条
（4 short），soft+pin-access refine 为 20 条（9 short）；只做 refine 为 32 条。
强制 hard 后无 short，但有 6 条 spacing，均是 GXNOR2X1 单元边缘的 MET2 OBS
距电源条 90 nm，小于要求的 100 nm。对这 6 个单元及一个相邻单元各右移一站点
（200 nm），原厂宏视图重载 DRC 为零。完整候选共移动 18,269 个单元；54,132
个实例的 master、18,096 个固定位置、所有网络和电源网格均保持不变。
固定目标的负向控制已确认会在写出候选之前拒绝。此候选已在独立工作区重跑布线
及完整下游检查。该候选完成布线后，原生及原厂宏复查均为 192 条 DRC：
183 条 MET2 spacing、9 条 short，其中 185 条涉及 VDD/VSS。布线前零 DRC
没有保持到布线后，仍未 clean。固定同一布局，仅将上层改为 T4M2 的独立原生
布线在第 7 轮仍有 37,361 条过程违例，超过 5,000 的提前停止门限；
将下层改为 MET3 的另一组在 pin access 阶段因找不到路径而 SIGABRT。
这两组没有可接受的布线产物，不能以更多布线层代替 PG 避让修复。
脚本从原 ECC 可执行文件的 PYZ 读取原版 Python 模块；没有修改已安装工具。
实际调用发布版 `force_mode_config(..., LEGALIZATION)` 确认会把输入的 skip=0
覆盖为 1；不能声称仅通过持久化参数便强制重跑。隔离组件实验和原生自动流程
分别计入结果。阶段输入、原厂/派生视图的正反控制见 [pg_legalization.json](pg_legalization.json)。

完整约束、去除 G master 的候选在布线后仍有 215 条 DRC，其中 213 条电源相关
MET2 spacing 的报告框均与信号过孔包围到垂直 PG 轨的间隙完全匹配。实测间隙
15～80 nm；这是几何定位，尚不证明 router 内部哪一步造成问题。
增加 200 nm 余量并按站点/行向外取整的 759 个放置禁区，未得到可接受候选：
Sizer legalize-only 返回成功但未移动单元，独立复查仍有 16,354 个可移动实例
与禁区重叠；DreamPlace hybrid-hard 因宽单元无合法保留位置而拒绝输出。
后者也反映这组整单元禁区过于保守，不能仅据此判定工具无法实现该设计。
原生 PA-refine 对照移动 14 个单元，原厂宏布线前 DRC 为零，后续布线独立评估。
这些对照不修改实际 PG、PDK 规则或签核门限，也不将布线前 clean 当作最终 clean。

## F16：Sizer 读取逐引脚 slew 约束后中断，但阶段仍显示成功

七个带 PAD 的整芯片基线在 preplace 和 timing_optimization 日志中均有
`STA-0100 unsupported object type Pin`。ECC 原生 STA 支持该逐引脚命令，
内部 Sizer 的 OpenROAD/OpenSTA 不支持；SDC 从此处中断，后面的 fanout 16、
SPI multicycle 和其他例外未全部载入。preplace 明确记录回退到 fanout 32，
而原生阶段状态仍是 Success。因此这些案例不能作为完整约束下的实现验收。
它们的最终原生 STA 和物理违例仍保留为实际观察，不因发现此问题而删除。

`prepare.py --sizer-conservative-slew` 在检测到 OpenROAD 的 `ord::get_db` 时
采用全设计 0.75 ns slew 优化目标；该目标比原先仅针对核心引脚更严格。
ECC 原生最终 STA 仍执行原来的逐引脚命令，所有 IO 预算、fanout、例外均保持。
没有修改工具、PDK 或放宽签核门限。小模型正反控制验证原版 OpenROAD 在中途
报错，而适配后能读到末尾；原生 STA 修改前后时序 JSON 逐字节相同。
实际完整 PLIC preplace 组件检查无错误，并确认读入 fanout 16。整芯片 I2C、
WDG 后，七个新案例的 preplace 均通过同样检查，全部确认 fanout 16，
七组综合统计与各自旧基线完全一致。完整约束主矩阵现均已在布线阶段终止，
原因见 [评估汇总](ASSESSMENT.md)；前置约束加载通过不代表最终实现通过。

PLIC 未加 PAD 的一个角有 654 个 fanout 违例，独立诊断也得到相同数量；这些网
在 DEF 中均为 USE SIGNAL，包含 reset/data buffer。CTS 默认 fanout 32 与
SDC 16 的差异不能单独解释这些违例，仅修改 CTS 上限不足以证明修复。
报告采集器现在独立审计 Sizer 日志，不再只依据原生阶段 Success。
证据及脚本见 [sizer_constraint_loading.json](sizer_constraint_loading.json)。

## 局部布线修正实验

内部 Timer `core-pg-blocked-noicg-100` 已完成 17 角布线后 STA：setup 最差
0.735 ns、hold −0.488 ns，hold 17 项、transition 196 项、capacitance 40 项。
全部报告的负 hold 路径均为 MISO 输入捕获。相同布线网表/SDC/SPEF 的独立诊断在
FF/−40°C/Cbest、SS/125°C/Cbest 分别得到最差 hold 0.085633、0.401308 ns；
MISO hold 分别为 0.243448、0.944043 ns，支持 F12 的生成输入时钟问题。
SS 仍有 9 条 slew 和 3 条 cap 违例，FF 有 1 条 cap 违例，不能因为 hold 语义
差异而忽略真实 DRV。原生 harden 因 STA 门限失败被阻止，未生成 GDS；缺少
GDS 的检查尝试不计为图形验证通过。

独立 DRV 候选由 ECC Sizer 的 `-preplace` 修复组件读取布线后 SPEF 产生。
此模式采用理想时钟与零 fallback wire RC，因此仅作为候选生成，不作为布线后
时序验收。产生 14 处 master 替换、无增删实例。278 条 no-SPEF-pin 提示逐一
核对为单端、无布线的 LEF OUTPUT 悬空网；额外错误和缺少寄生的带负载网均由
负向检查确认会被拒绝。候选仅重放这 14 处替换到原布线前 DEF/Verilog，保留
独立综合网表，重新合法化和完整布线检查。初次合法化因未指定 routing layer
出现 EST-0015，即使退出零仍被拒绝；显式设置原有层范围后复跑无该错误。
首轮重新布线后原生 DRC/LVS 均为零，等价通过，原厂 SRAM LEF DRC 为零。
17 角 setup 最差 0.877 ns，hold −0.484 ns；transition 违例降至 74、cap 降至 1。
负 hold 仍全部是 MISO 捕获，不能据此忽略 ECC 的失败门限。
第二轮增加 5 次单元替换，17 角原生 transition 降至 64、cap 为 1，setup
回退至 0.603 ns。SS/Cworst 独立诊断的 slew 为 2、cap 为 1，setup 从首轮的
0.908199 ns 回退到 0.693407 ns；不能只看 DRV 数量选择最佳方案。
第三轮另换两个驱动单元，SS/Cworst 独立诊断 setup 回到 0.902992 ns，hold 为
0.433978 ns，slew/cap 均为零；FF/Cbest hold 为 0.086110 ns，也无 DRV。
原生布线 DRC/LVS、等价及原厂宏复查通过。17 角原生 STA 最差 setup 0.820 ns、
hold −0.500 ns；transition 仍有 62 项，cap/fanout 为零，尚未闭合。
其中剩余弱驱动的实际 master 是 GOAI31X1_9TSVT，实例名字仍含 OAI31X0P5；
已从逐阶段 DEF 核对其在 placement 阶段被替换。原厂 Liberty 对该 GOAI master
设有 dont_use/dont_touch，不能按实例名推测实际驱动能力，也不能把其用途限制
解释为已经获得工艺使用批准。第三轮仅用函数/引脚一致的正常 OAI master 替换。
补查 WCL/−40°C/Cworst，独立 STA 仍有 26 条 slew 违例，集中于五个 HVT 驱动；
ML/125°C/RCworst 独立检查无违例，而原生有两条 transition。第四轮据此提出
五个同驱动规格的 HVT→LVT 替换，继续检查全部原生角及快角 hold。不能以先前
两个角通过宣称闭合。证据见 [drv_size_experiment.json](drv_size_experiment.json)，
第四轮完成 17 角：最差 setup 1.009 ns、hold −0.500 ns，transition 降至 34，
cap/fanout 为零；DRC/LVS/等价及原厂宏 DRC 通过。WCL/Cworst 的 26 条 slew
已经消除，独立快角 hold 仍为 0.086110 ns。剩余原生 transition 位于
MAX/Cbest、MAX/Cworst、MAX/RCworst 和 ML/RCworst，独立 17 角复查确认 MAX/Cbest 与 MAX/RCworst 各有两个 SRAM A[8] slew
违例，最差超出约 0.017858 ns。其 BUFX24_9TLVT 驱动已经达到库内最大规格，
需要调整缓冲分布或位置。不能将剩余原生 DRV 全部归为工具差异。
第五轮将上述最大规格 buffer 移至靠近 SRAM 负载的位置，实例和连接保持不变。
手工提案只移动该 buffer；原生合法化还调整了另外 24 个可移动实例，并将其
最终位置确定为 (1123800,527600) FS。固定宏位置不变，不能将该轮结果归因于
严格的单实例位置对照；实际差分保存在同一实验记录中。
原厂宏 LEF 复查 DRC=0，独立 17 角检查中这两个 A[8] 引脚不再违例；最差
setup/hold 为 0.950927/0.085800 ns。但 MAX/Cworst 出现 4 条 slew 和 1 条 cap，
WCL/Cworst 出现 9 条 slew，涉及另外三个驱动单元。其余 15 角未报 DRV。
第六轮保留 buffer 位置及此前 25 个实例替换，对这三个单元选择更强或更低阈值
的正常 master，核对原厂 Liberty 引脚和函数一致后，重新合法化、完整布线及
检查。不能用前一轮通过的角代替新布线的验收。各轮均未取得完整签核通过。

第五轮原生 17 角最终为 setup 1.034 ns、hold −0.482 ns，transition/cap 为
16/1，原生 DRC/LVS/天线及等价通过。第六轮独立 17 角的最差 setup/hold 为
0.948345/0.085800 ns；原厂宏 DRC 为零，WCL/Cworst 仅剩另一个
GAOI21X2_9THVT 驱动网的两条 slew，最差超限 0.005747 ns。第七轮只对该
驱动选择函数/引脚一致的 AOI21X2_9TLVT，继续全部检查。原生检查尚未通过，
独立诊断不用于覆盖其失败门限。

修正 Sizer 约束的 I²C 整芯片主矩阵已在详细布线第 7 轮停止：12,256 条过程
违例超过原生 5,000 条提前终止门限。此数不是最终 DRC，说明完整加载约束本身
未解决布线收敛问题；电源轨间距及强制避让实验仍独立运行。
同布局的中间产物导出对照显示，第 4 轮的 MET1～MET3 违例网格集中在 core
逻辑区，网格中心均不落在 SRAM 内部或 IO 环。网格命中数不是独立 DRC 数，
不能仅据空间分布推断具体网络和规则类型，详见物理检查记录中的热图及原始 CSV。

保留低层 PG 金属阻挡后的内部 base、PLIC 案例在全局布线拥塞检查提前停止：
最大边 overflow 分别为 10、9，门限要求小于 4；总 overflow 为 536、490。
这不是最终 DRC 数。`route-top-t4m2` 分叉增加可用布线层，按 ECC 的参数依赖
重新执行布局及后续步骤；保留原始失败和最终检查门限。整芯片 base 的同类 T4M2
实验通过全局布线，但详细布线第 7 轮因 38,607 条过程违例超过 5,000 提前停止。
这组仍有原 Sizer SDC 载入问题，也不是固定布局的纯布线层比较，不能据此宣称
更多层保证收敛。GPIO 的同类完整分叉也在详细布线第 7 轮以 40,060 条
过程违例提前停止；PLIC 同类分叉为 44,001 条。均不是最终 DRC 结果。

GPIO 内部 SoC 原生布线和独立原厂 LEF 检查均发现 1 条 MET2 spacing：
SRAM WEB 总线过孔到 Q[0] 引出线只有 65 nm，tech LEF 要求 100 nm。
在独立 DEF 副本将 WEB 的 MET3 总线及相接的过孔坐标上移 50 nm 后，
原厂 LEF 重载 DRC=0；电气端点列表与所有其他网络保持不变。
200 nm 的试探增加了 181 条违例，25 nm 的试探仍剩 1 条，均保留而未采用。

`apply_layout_eco.py` 验证原始/候选哈希、单网几何差分和端点不变，并在新工作区
重跑 LVS、DRC、LEC、RCX、STA 等后续检查。故意改变一个 WEB 端点的负向输入
已在创建工作区前被拒绝。正式 `macro-escape-50nm` 已通过原生 DRC=0、LVS=0、
布线后等价检查；RCX/17 角 STA 已完成。ECO 与原案例汇总相同：最差 setup
0.885 ns、hold −0.383 ns，hold 16 项，跨角 transition/capacitance 违例 903/70 项；修正一条走线不能
替代这些时序检查。这是外部几何 ECO，不计为 ECC 自动布线达到 clean。

旧的 WDG 未加 PAD 案例完成 17 角 STA，setup −3.665 ns、hold −1.201 ns，
transition/cap/fanout 分别 2664/17/12699 项，LVS 有 2 项错误。原生 DRC 为零，
但用原厂 SRAM LEF 重载发现 1 条 MET3 信号到 VSS 的间距违例；此案例使用的旧
M4 接入视图没有保留全部低层 PG 阻挡。PLIC 同类案例原生和原厂复查均为 30 条。
这两例都还有 F16 的约束载入问题，不计为完成签核。新七分支矩阵使用保留阻挡的
宏视图和已验证的 SDC 兼容处理。证据见 [physical_validation.json](physical_validation.json)。

## LVS 独立输入负向控制

对单宏布线后的正向案例，ECC LVS 为 0 错误。在独立工作区只将参考 Verilog 中
`address_q_0__reg_p/D` 从 net28 接到 net27，保持 DEF、实例数和网络总数不变。
ECC 检出两处 Net 差异，分别准确指向参考网表和 DEF 的该 D 引脚，并阻止 clean
质量门通过。脚本确认原始正向网表及 DEF 哈希未变。此结果验证了独立参考网表
确实参与比较；它仍不是晶体管级 GDS/CDL LVS。复现入口为
`diagnostics/check_lvs_independence.py`。

## 约束适配后的独立案例

`--frozen-sdc` 先调用 ECC 创建工作区，再仅将 `config/db_ecc.json` 的
`INPUT.sdc_path` 指向冻结的完整 SDC。使用的是 ECC 已有的完整 SDC 兼容加载分支，
未改工具代码；修改前后哈希在 `workspace_adapter.json` 中。与五字段案例分开。
`core-contract-100` 的综合 STA 已确认 Timer 两个、WDG 一个首级同步器 D 引脚匹配。
完整流程仍需逐阶段确认冻结约束被沿用；不能提前标记时序通过。

ECC 原生 DRC 使用 tech LEF 规则，覆盖范围不等同 foundry 全层 GDS DRC。
LVS 的独立网表读取已在当前 Python 调用链中确认；同版 `idm.h` 返回独立的
Verilog service 与 DEF service，LVSInterface 分别读取两者。仓库 README 关于临时
共享 DEF 的描述已过时。实际运行仍需核对其输入，并进行错误注入验证检查能力；
DEF/LEF 连通检查并不等于晶体管级 GDS/CDL LVS。

## F17：功耗入口的大集合 slew 约束加载耗时

同一 ECC 二进制、同一视图和小型 buffer bank，对比 STA 与 power 的入口。
200 / 2,000 / 8,000 个引脚的 `set_max_transition`，power 分别耗时
37 / 3,470 / 73,522 ms；STA 分别为 0 / 6 / 71 ms（毫秒时钟分辨率）。
这是本机这一组独立进程的测量，显示 power 入口明显超线性的载入成本，
不能把它归因于网表功耗计算本身，也不把这些时间外推为所有机器的上限。

PLIC 完整布线输入的隔离追踪中，`get_pins` 在 524 ms 内返回，随后进入
`set_max_transition`，到 180 秒测试预算结束仍未返回。旧 PLIC/WDG 正式运行
的抽样栈也位于 Tcl 调用中；保留其原始日志和未完成状态，不虚报功耗结果。
小样例脚本为 `diagnostics/probe_sdc_loading_scaling.py`；它同时记录输入、
查询数量、命令前后时间戳和原生库哈希。证据见
[power_constraint_scaling.json](power_constraint_scaling.json)。对 raw pattern 写法过滤空匹配后，完整 PLIC/WDG 网表分别核对
122,463 / 136,419 个有效 slew 引脚集合一致；隔离原生 power 初始化和计算
均完成。变更门限、删增目标、重复目标和错误对象类型的负向输入已被拒绝。
完整 PLIC TT/TYPICAL 对照的原生 QoR 和 timing_paths 文件逐字节一致。
随后在独立正式工作区仅重跑 power 及后续步骤，PLIC/WDG 的 power 阶段均成功，
报告与组件对照逐字节一致。两组仍因 EMIR 缺输入及继承的时序/物理失败而无法
导出签核包；没有用诊断结果覆盖这些失败。默认无向量功耗也不是经过工作负载
验证的封装供电/IR 模型。

## F18：布局阶段选择了 Liberty 标记为 dont_use 的 G 系列单元

完整约束的 I²C 案例在 preplace 结束时没有 G 系列实例；placement 后出现 117 个，
diff_opt 后为 143 个，diff_sizing 后为 195 个，共 56 种 master，并保留到布线前。
已逐项核对发布库，这 56 种均标有 `dont_use : true` 和 `dont_touch : true`。
当前公开的 PDK `dont_use` 配置文档描述的是综合禁用表，不能据综合检查通过推断
布局阶段也完整遵循了库的单元选择限制。额外的原生数据库快照确认，上述 56 种
G master 全部与普通替代 master 落在同一候选 family 范围。固定源码的
`LibertyDataExporter::exportCells` 按逻辑签名分组，该函数没有过滤 dont_use/dont_touch。
这补充了候选导出层的证据；实际选择仍以完整流程的阶段网表为准。

全部 56 种都能找到同名去掉 G 前缀的普通替代 master：信号引脚、方向、输出
函数及 ff/latch 签名一致，且普通 master 未设置 dont_use。独立候选替换 195 个
实例后，原生合法化没有再移动单元；原厂宏 LEF 布线前 DRC 为零。
重布线后仍有 215 条 DRC（214 条间距、1 条短路），LVS 也报告 1 条短路；
原厂宏复查与原生检查一致。相比未替换候选的 216 条 DRC、2 条 LVS 短路，
单独禁用 G master 没有解决主要的布线间距问题。该候选原生等价已证明，
多角时序仍须另行审核，
不能将签名一致作为全电路等价或流片通过。原候选和失败也保留。证据见
[g_master_eligibility.json](g_master_eligibility.json)。

## F19：原生 QoR 有电气违例计数，但缺少逐引脚清单

内部 Timer 第八轮原生 17 角已完成：setup 最差 1.056 ns、hold −0.500 ns，
17 个角各有一条 hold 失败；cap/fanout 为零。slew 剩余 17 项，均在 WCL/Cworst。
原生 DRC/LVS/等价和原厂宏复查通过。独立的相同布线、约束和寄生 17 角检查
已全部通过 setup/hold 与 slew/cap/fanout，但不能覆盖原生失败门限。

实际原生输出保留了 QoR 计数与时序路径，没有 `max_transition` 或
`max_capacitance` 逐引脚报告。固定源码 `ecc-tools@b45271f` 中，
`QorSummaryBuilder` 统计 `electricalChecks()`，`ElectricalReportWriter` 也已实现
逐引脚清单；然而 `TimingReporter::writeReports()` 只调用路径、QoR 和
timing JSON writer，没有调用该 electrical writer。
源码文件按 Git blob 核对，并与实际输出文件清单分别保存。

这是报告可诊断性的限制，尚不能证明剩余 slew 项是错误结果。后续需要取得
原生逐引脚 actual/limit，再区分约束、测量阈值或时序传播差异；当前候选保持
未通过状态，不继续用盲目增强驱动替代定位。证据见
[native_electrical_reporting.json](native_electrical_reporting.json)。

## F20：20261207 版详细布线的修复预算没有公开参数入口

完整约束 I²C 去除 G 单元的候选在 16 轮普通详细布线后，原生日志明确记录：
内部过程计数 645 大于 100，跳过最终修复。最终 router reporter 与独立原生 DRC
均为 215 条；过程计数 645 不是最终独立 DRC 数，不能混用。

固定公开源码将普通迭代数、提前停止和最终修复阈值写在 DetailedRouter 内。
Config 和 RTInterface 未暴露这些预算参数，区域布线入口也没有有效区域输入；
实际安装模块的 Python API 同样没有详细布线局部修复入口。源码按 Git blob
校验，二进制另记 SHA，未声称两者已完成可复现构建验证。

这些阈值控制工具投入多少搜索，区别于最终 DRC 必须为零的验收门限。
当前没有修改二进制或伪造配置参数；继续探索实际可用的放置与布线层配置。
证据见 [router_repair_policy.json](router_repair_policy.json)。

## F21：原生 STA 存在非保守 RC 回退，质量门未单独阻止

完整约束 I²C 去除 G 单元的候选完成全部 17 角，日志共记录 544 次 RC 接收端
阈值穿越失败，涉及 8 条不同连接弧。它们包含 IO 的 A/OE 引脚，也包含同一
IO 控制网上的一个核心逻辑接收端。该数字是告警次数，不是违例路径数。

更小的三信号 IO 环及另一个带键合 PAD 的对照，各自在全部 17 个日志中
记录相同类型告警，各 68 次，
定位到 `buffer_coord:Y → u_spi_sck_pad:A`，然而原生 setup/hold/DRV 质量门均为
pass。因此此前的微型 IO 环“原生门限通过”仍是实际观察，但不能视为有效完整
时序签核，也不能用它证明只有较大设计才会遇到该问题。

固定公开源码 WireDelayCalculator 在这类计算失败时返回零线延迟和源 slew，
并给弧设置失败标记；这不是同时保守覆盖 setup/hold 的界限。最小 TT 对照进一步定位了一个触发机制：PDBSDU 的 A 引脚关联 VDD/COREVDD
1.2 V，但库级 nom_voltage 为 3.3 V。源码接收端阈值计算取单元级标称电压，
没有在此入口解析引脚的电源关联。50% 阈值因此成为 1.65 V，超过 1.2 V 驱动。

四单元、两节点 100 Ω/10 fF 线网模型上，原始库产生 4 次回退；仅在私有诊断副本
把 nom_voltage 改成 1.2 V 后为零。核心单元负载和无 RC 对照也为零。原始案例
的 timing JSON 明确标记 rc_nonbounding，load:A 线延迟为零；该属性修改对照中
恢复为非零。原 PDK 没有改动，这个改变库级电压的副本不能正确代表全部 IO
电压域，不可作为签核修复。

完整 I²C 的 17 个时序 JSON 中有 76 条已报告路径携带 RC 失败标记；这是报告
范围内的计数，不是全设计路径总数。最小对照仅隔离一个 TT A 引脚触发机制，
尚不能量化整芯片误差或解释其他时序问题。逐日志、逐弧证据见
[native_rc_fallback.json](native_rc_fallback.json)。

## 检查结果的解释

首轮失败时 `signoff inspect` 返回命令成功，但实际状态为 `blocked`；
`signoff export` 拒绝缺少布线、DRC/LVS、STA、RCX 等证据的包。报告保留两者原文。
单宏 M4 接入案例完成 harden 后，`signoff inspect` 为 `attention`，尽管 EMIR
仍为 `Incomplete`，ECC 允许导出 `signoff.tar.gz`：该版本将 EMIR 作为 advisory。
因此包导出成功也不能等同流片签核通过，需同时查看检查状态和覆盖范围。
PDK main **已发布** Calibre TVF/SVRF 格式的 DRC、LVS 和天线 deck，不能把它们
列为缺少的 PDK 数据。固定 ECC runner 使用 iDRC 的 LEF/DEF 规则、iLVS 的
独立 Verilog/DEF 连通比较，以及 iMJ 的 LEF 天线属性；实际配置未加载这些 deck。
全层 GDS DRC、器件级 LVS/ERC、密度和 latch-up 等检查属于当前工作流覆盖限制，
并没有取得等价 deck 执行证据。规则文件 SHA、runner 和实际案例输入见
[signoff_coverage.json](signoff_coverage.json)。

原生天线检查确有覆盖：微型带 PAD 案例检查 39 个网、40 个 gate pin；WDG
no-ICG 内部 SoC 检查 45,546 个网、107,724 个 gate pin，均为零违例，
skipped_segments、partial_areas_dropped、pins_missing_antenna_info 均为零。
这证明原生 LEF 检查执行成功，尚未证明与发布的完整 Calibre deck 等价。
真实 EMIR、缺失 PAD 使用说明和封装批准仍单独列为缺失输入。

## F22：允许 MET1 后，默认后插 filler 引入大批新冲突

同一去除 G 逻辑 master 的 I²C 布局在 20261207 原生 MET1→MET5 布线后为
19 条 DRC，正式 filler 后为 206,304 条；原厂 SRAM LEF 复查逐条一致。
原有 55,127 个实例的 master、位置和信号端点保持一致，新增 141,534 个填充
实例包含 FILLCAP、TAPX1 和 GFILLCAP。175,969 条 MET1 短路中，175,630 条
标记与新增实例的 MET1 pin/OBS 正面积重叠，另 339 条保留为未匹配。

这说明组件级布线低违例数不能代替最终填充版图检查。等价通过只证明逻辑，
LVS 与物理门仍失败。显式普通 filler 名单的候选通过原厂宏复查后仍是 19 条，
与填充前清单一致；普通填充与默认填充的逐行覆盖区域完全相同，正式后续检查
正在重跑。这个对照并未确立 decap、tap 或 EMIR 策略；
不会通过删除 filler、屏蔽其障碍或省略最终检查来取得通过。该问题当前证据
绑定 20261207，不能假定新版的同一参数也已验证。见 [填充检查证据](filler_stage_integration.json)。

## F23：宏端口接入与过孔包围形状需要在最终图形中复查

20261207 的 I²C MET1 候选在 5 个 SRAM 端口上，已有 M1 线进入原厂声明的
M1 引脚，却又在端口处加入 M1/M2 过孔并触发 cut short。原厂 GDS 复查确认
相关端口的 M1/M2/M3 金属和宏内 VIA1/VIA2 都存在。移除外部多余过孔后，
完整填充版图的原厂宏 DRC 从 19 降至 14，没有新增违例；这项几何检查不等同
器件级 LVS。继续选择已有 PDK 过孔形状、调整接入和同网金属后降至 5 条。

最后 5 处涉及 M2 电源条。局部供电条等宽左移 50 nm 绕行、匹配过孔包围形状，
并将 4 个现有面积补片向右增加 20 nm 后，新旧 ECC DRC 引擎均得到零违例。
各供电条宽度仍为 300 nm，所有供电过孔和端点保留；绕行增加的总中心线长度
为 500 nm。补片不增加时仍有 4 条面积违例，增加 50 nm 则有 4 条间距违例。
失败的参数与产物全部保存，没有采用豁免或修改原始库图形。

这是外部物理 ECO 的结果，不能归为 ECC 默认布线自动收敛。该候选已在独立
工作区通过原生 DRC、信号及供电 LVS、原综合网表等价和九角 RCX。天线分析
为零违例，但工具保留 advisory 提示；17 角时序及后续 signoff 仍在运行。
零 DRC 不证明功耗完整性、全角时序或工艺 GDS 签核。证据见
[局部修复报告](m1_physical_repair.json)。

## F24：发布资料的网格正文与修订记录不一致

同一设计规则手册第 19 页要求网格为 5 nm 的倍数，但第 117 页 V1.1.3
（2025-07-08）记录“精度从 0.005 改成 0.001”。发布的两个技术 LEF 都指定
1 nm manufacturing grid。直接读取冻结原厂 SVT GDS，未放置的 MX4X3_9TSVT
的 19 个 MET1 多边形中，有 4 个含非 5 nm 坐标。

因此仅按正文统计非 5 nm 坐标，不能证明原厂单元或 ECC 布线违反当前工艺。
这项记录归为资料歧义，保留实际发布的 1 nm 输入，不擅自吸附原厂图形，
也不将筛查计数当作 foundry DRC 违例数。证据包括原始 PDF、修订页图像、
原厂 GDS 和层次变换检查，见 [制造规则筛查](manufacturing_screens.json)。

## F25：布线 DRC 为零仍存在金属密度不足

完整填充的 I²C 修复版图通过原生 LEF/DEF DRC，但恢复原厂 master 后的同一
GDS 在独立密度筛查中仍失败。每层取 961 个 100 µm 窗口，步长 50 µm；
MET2/MET3/MET5/T4M2 分别有 35/1/226/163 个窗口低于所选下限，MET1/MET4
无低密度窗口，所有层均无超上限窗口。没有排除标记覆盖这些窗口。

筛查按绘制金属减 slot、加 dummy 的多边形并集计算面积，重叠只计一次；
已用已知面积图形验证。它没有执行工艺 deck，不覆盖完整窗口边缘及密度梯度
语义。不能作为 foundry 签核，也不能因为原生 DRC 0 而忽略这一填充缺口。
没有向当前候选添加 dummy；后续任何填充必须重做物理、RC 和时序检查。

普通 filler 对照仍保留原有 15,118 个 tap 和 2,431 个 decap，全部原实例属性
一致；这与工艺金属 dummy 填充是不同问题。计数不构成 latch-up 或 IR/EM
验收，详见同一 [制造规则筛查](manufacturing_screens.json)。

## F26：base 的信号违例集中在窄 SRAM 通道附近

新版强制电源轨避让及 MET1 布线后的 base 有 524 条 DRC，只有 2 条涉及供电网。
439 条标记距某个 SRAM 边界不超过 500 nm，部分宏间通道只有 0.745 µm。
七分支分别有 9/3/6/6/6/7/2 对相向宏边界间距小于 6 µm；这不是工艺间距
违规判定，只是相对于配置的宏 halo 和布线需求的几何诊断。

首个 base 对照只移动 9 个宏，全部宏间至少留出 12 µm，但上移后顶部供电
通道不足，两个 IO PG 端口没有接通。严格检查拒绝该候选，没有关闭连接门限。
后续对照同时保留顶部 24 µm 供电通道，共移动 11 个宏；独立膨胀矩形、边界
和轨道检查通过，floorplan 的 18 个 IO 供电端口全部接通，CTS 也已完成。
首次时序优化被主机 `systemd-oomd` 终止；受限恢复完成时序优化，核对了源、
PDK 视图、原综合网表和 100 MHz SDC 哈希，Sizer 未见错误日志。router 处理
31,684 个 pin-access box 后进入详细布线，第 7 轮以 12,732 条内部过程违例
超过 5,000 阈值而提前停止；其中 MET1/2/3 过程计数为 4,001/4,306/4,275，MET4 为 150，MET5 为 0；该表不是规则分类或最终 DRC。ECC routing 状态为 `Incomplete`，缺少 routed DEF
和 netlist。20,462 个 access 违例及后续迭代数均不是最终 DRC。两组都保留
master 和容量，从头重建供电和实现，不在已有布线上移动宏。通道假设还没有
解决布线问题。输入、参数及终态日志见[宏通道评估](macro_channels.json)。

固定该检查点、仅将起始布线层由 MET2 改为 MET1 的 20261207 对照也已终止。
第 7 轮内部计数为 8,578，比原对照少 4,154，但仍超过相同的 5,000 停止阈值；
没有最终布线 DEF/netlist，也没有最终 DRC。这个结果支持继续评估起始层参数，
不支持宣称宏通道问题已经解决。相同 MET1 检查点的 20261208 路由器对照已完成，
生成的 DEF 原厂宏 DRC 为 2,457 条，其中 1,782 条涉及供电网；输入版图的布线前
原厂宏 DRC 为 72 条。过程计数与最终 DRC 的统计范围不同，不能据此计算违例下降比例。
该组件候选尚无填充及后续签核结果；强制电源轨避让对照已冻结，等待重任务空位。
未放宽阈值或修改宏端口，见[宏通道评估](macro_channels.json)。

## F27：WDG 局部接入修复的能力边界

相同 WDG MET1 布线组件在外部物理 ECO 后，从 57 条原厂宏 DRC 降至零，
新旧两个 ECC 引擎复查一致。修复涉及既有过孔包围选择、密集引脚的相邻信号
线协调绕行，以及七段 M2 电源条的等宽绕行。没有修改原厂 LEF、减少实例或
放宽规则。失败参数和逐步精确重建记录均保留。

使用独立布线前网表的原生 LVS 检查通过，全部信号网与 VDD/VSS 连接无开短路，
实体对比无差异。该诊断还在已知 clean 的 I²C 版图上验证：只改参考网表中
一个输入端的网络归属、保持实例及网络数量不变，原生比较仍能拒绝错误参考。

完整流程首次重跑被主机 `systemd-oomd` 中断，受限恢复工作区现已完成原生
布线与填充，并将外部修复导入实际 221,138 实例版图。原生 DRC/LVS 为零，
天线分析零违例，原综合网表等价证明成功，九角寄生提取全部通过。
当前版图的 141,068 个 slew 约束目标已验证完全一致。先前 STA 与功耗并行的受限任务
被主机 `systemd-oomd` 终止；当前恢复使用原生单阶段入口，STA/功耗/EMIR/harden
按序执行，内存限额不变。两个 ECC 版本对填充版图的原厂宏 DRC 复查均为零。原始
ECC 导出 GDS 的 master 几何核对失败；恢复原厂 master 后通过的几何一致性筛查不构成
电气或工艺签核。17/17 个 STA 角现已完成，最差 setup/hold 为 −2.486906/−1.049352 ns，
时序门限失败。680 条已报告路径中 170 条带非保守 RC 回退，原生频率数值不具备签核资格。
功耗仅使用默认活动率；EMIR 因回流地映射缺失中止，harden 被 STA 阻止，签核导出被拒绝。
详见[WDG 时序终态](wdg_clean_timing_progress_20261209.json)。
这扩展了填充规模的能力证据，但不证明原生布线器自动收敛；器件级 LVS 和工艺 GDS DRC
尚未完成。资源中断不作为路由器收敛结论。证据见 [WDG 修复](wdg_physical_repair.json)和
[独立参考验证](native_lvs_validation.json)。

## F28：IO 电源单元的 EMIR 回流地配置缺失

I²C 物理 clean 候选的正式 EMIR 在读入原生逐电源功耗表时中止：
`IO_POWER_vdd_bottom_0/VDD` 缺少回流地，当前 `supply_ground_pins` 为空。
逐行审计 414,783 条原生功耗记录，90 条没有 ground 字段，其中 78 条电流非零：
VDD 为 44 条，VDDD 为 34 条。没有改写原始功耗表或厂商库。

对应 Liberty 的电源域、PG 类型、逐轨电压和 DEF 全局连接支持显式配置
`VDD → VSS`、`VDDD → VSSD`。全部受影响实例都已核对，缺映射、跨电压域回流、
虚构引脚、缺少地连接和交叉地连接五种负向输入均被拒绝。保持原功耗表、版图、
SDC、SPEF 及严格 PG 策略的独立原生复测已完成：数据读取匹配 207,627 个实例，
没有未知功耗记录；原来的回流地报错消失，随后在供电接触检查中因
`PG pin has no graph contact: instance 7466/VSS` 中止。运行约 2 分 13 秒，原生
阶段状态为 `Incomplete`，尽管 CLI 退出码为零。部分 coverage TSV 没有完成，
不能按文件存在或输入记录匹配率 100% 宣称物理供电覆盖通过。

它与 F04 的真实工艺/封装供电输入缺失是两个问题；补齐引脚关联不会使测试
工艺文件具备签核资格。完整证据见[回流地配置审计](emir_return_metadata.json)。

原生 PLOC 文件另外只列出了 VDD 的 1,131 个源和 VSS 的 1,051 个源，没有
VDDD/VSSD 源。按实际 DEF 电源连接归类，原功耗表的 VDDD 域有 45 条非零记录，
合计约 29.796 µW。这些是原生默认活动率下的输入数值，不是经过工作负载验证的
芯片功耗；它们说明当前源域覆盖不完整。供电图接触错误与源输入缺口分别保留，
见[供电源覆盖审计](emir_source_coverage.json)。

## F29：EMIR 未将仅由相邻宏引脚形成的连续金属视作等价线图

在固定 PDK 技术 LEF 下，以两个合成宏构造三个小用例，分别在 ECC 20261207
和 20261208 的原生 EMIR 组件运行。VDD/VSS 均有显式源，负载电流、引脚关联
固定，`allow_unmapped_pg_pins=false`，未删除负载或放宽覆盖要求。

| 表示方式 | 独立金属几何检查 | 两版原生接触检查 |
|---|---|---|
| 相邻 LEF 电源引脚接触，DEF 线仅覆盖右侧宏 | 每个电源网连续 | 拒绝：左侧 `instance 0/VDD` 无图接触点 |
| DEF 线延伸到左侧，新增表示完全位于原有引脚金属内 | 与上一组导电金属并集相同 | 通过：显式负载均有接触，未映射电流为零 |
| 右侧宏移开 200 nm | 每个电源网分成两个连通区域 | 拒绝：左侧无图接触点 |

这确认了两版原生 EMIR 对引脚邻接和显式线段的建图覆盖不同，与整芯片 I²C 的
缺接触点错误一致，但尚未逐一证明整芯片所有接触点的成因。小模型中的电阻/EM
参数是测试输入，正向用例仅证明该组件的接触检查通过。它不提供真实宏电阻模型、
封装模型或 IR/EM 签核结论，也没有据此修改生产版图或开启缺接触点豁免。
完整输入、独立金属并集、正负用例及两版原生产物见[邻接表示对照](emir_pin_abutment.json)。

实际 I²C 填充 DEF 与原厂 IO LEF 的只读审计发现，`IO_POWER_vdd_bottom_0/VSS`
没有显式电源线接触，其 MET4 引脚却与相邻 `IO_POWER_vss_bottom_0/VSS` 在
x = 179.5 µm 共边，后者具有 MET2/MET4 线接触。该实例在 DEF 中的零基序号
是 7466；本审计没有独立导出原生数据库 ID，因此不将序号直接当作原生错误
编号的证明。同一逻辑引脚不同形状间的宏内连接依赖 LEF 接口约定，未提取
宏内电阻或 via。详见[实际 IO 接触审计](emir_io_contacts.json)。

## F30：EMIR 用引脚外包矩形接触替代真实矩形接触，可接受断开用例

同一个电源引脚、同一 PORT、同层的两个矩形之间留出空隙，将 DEF 电源线放在
空隙中。独立几何检查确认，线的边缘距两个真实引脚矩形均为 1 µm；但 ECC
20261207 和 20261208 都完成原生 EMIR，报告负载全部覆盖、缺失接触电流为零。
本例有显式电流和两个电源网的源，没有开启缺接触点豁免。

保持全部矩形、DEF 线、端点及电流不变，只将两个矩形分别放入两个 PORT，
两版工具便报告 `instance 0/VDD` 缺少图接触点。另有线覆盖真实矩形的正向用例
通过，线移到外包矩形之外的负向用例被拒绝。四组、两版共八项原生运行已完成。

对应两个发布版本的源码均在 `wrapPowerPinShape` 中取 layer shape 的
`get_bounding_box()`，再将其范围用于建图，丢失了矩形之间空隙的信息。
因此原生 supply coverage 通过不能单独证明几何接触正确。这是与 F29 的
邻接漏连相反的误判方向；不能据此推断真实芯片已经断开，也不能将它归为
仅缺封装或工艺参数。完整原始输入、正负对照、源码快照、二进制哈希与实际
运行资源限制见[引脚空隙对照](emir_pin_gap.json)。

实际 I²C 的 440 个 IO 环实例中，VDD/VSS 各有 11 个引脚与显式电源线接触，
这些接触均命中真实矩形；VDDD/VSSD 没有显式线接触。本次未发现实例级
“外包矩形命中但任何真实矩形均未接触”的候选，不代表全芯片不存在该问题。
标准单元、SRAM 和仅经 via 的直接接触不在本次范围；负向原生用例的失败
结论不变，见[实际 IO 接触审计](emir_io_contacts.json)。
