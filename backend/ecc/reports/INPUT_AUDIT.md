# ECC 输入审计

状态：进行中。此文件不是实现通过报告。

## 固定输入

- PDK main：`daa0e7a246a81aac8c7cdc4eeb2bd4eacac7452e`，标识 `ics55-v2`。
- PDK 大文件：Makefile 固定 `v2-2026.10.28`，通过仓库提供的 archive/file SHA256 验证。
- 安装器仓库：`b37696e7895a487b1cea3f8c8be35415fa24bbcb`。
- 安装通道：`v0.1.0-nightly.20261207`，安装完成；构建提交与各组件版本见 `../toolchain.lock.json`。
- 分支原始 SHA 以 `../campaign.json` 为准；评估过程中不移动这些快照。

## 已确认的输入差异

| 项目 | 当前设计/旧流程 | PDK main / ECC 要求 | 处理 |
|---|---|---|---|
| 标准单元 | CX55 H7CR 7T | ICS55 v2，9T SVT/LVT/HVT | 重新综合映射，不能复用旧网表或声称同库比较 |
| IO | N55 `P65_1233_PBMUX` | main 提供 CDG 库，无该宏 | 用户确认迁移 main 配套 CDG；先验证 IO 行为，再按所属分支传播 |
| SRAM | 32 × 512×32，仓库内宏视图 | PDK main 没有该宏 | 显式声明附加宏，审计 LEF/GDS/Lib/CDL 和层映射 |
| 约束 | SYS 与相关 SPI_SCK，异步同步器、multicycle、IO 预算 | ECC 文档要求 timing template 输入 | 审计实际 SDC 支持；五字段模板不能替代完整约束 |
| 芯片边界 | 信号 IO 包装，电源/角单元等由后端补齐 | 完整芯片签核需要电源与 IO 物理闭合 | 内部 SoC 与整芯片状态分开记录 |

ECC 官方工作流包含其管理的 Yosys、ECC-DreamPlace、ECC-Tools 和 KLayout。
本任务替换的是工作流与证据链，并不声称 ECC 不依赖这些组件。

## 旧流程对比保留

WDG 原始源 `2de554b` 的旧流程产物位于 `build/physical/wdg_detail_checked`。
旧结论为内部 `rv32_soc`、TT、全局布线 RC 估计，独立重新加载检查仍有 18 条 MetalSpacing，
没有整芯片 IO/PG 签核和寄生提取；不属于已流片签核通过的基线。
七分支各自固定源提交中的预布局报告已逐字节核对 Git blob，并提取到
[legacy_reference.json](legacy_reference.json)。它们属于 H7CR 7T、五个标准单元/SRAM
角、预布局缓冲修复结果；以历史报告证据标记，不冒充重新执行的原始签核包。
WDG 的详细布线原始 inputs、acceptance、网表、DEF、独立 DRC 和等价报告另有哈希。
ECC 的 9T/CDG、多 RC 提取及不同实现边界不适合直接算作同条件 PPA 提升百分比。

## 当前未闭合事项

工具安装、PDK 资产校验和七分支 CDG 数字回归已完成。宏物理视图、完整约束接入、
ECC 签核覆盖及完整 padframe 的审计仍在进行。

当前源码的 v2 默认 STA signoff 仅 TYP/MIN；本项目显式配置五 PVT 角、17 组 PVT/RC 组合，
并为每角加载相应 SRAM 模型。首个尝试证实完整 SDC 即使通过 `pdk.overrides.sdc` 指定也被工作区创建拒绝。
后续尝试按五字段格式保留原始命令；ECC 自动追加的虚拟时钟、IO 预算、multicycle、
slew/fanout 和 OCV 仍需逐项审核，不把生成脚本当作源约束等价的证明。原始分支已分别建立不可移动的 detached worktree。
完整内部 I2C SoC 已通过 ECC 原生 DRC/LVS 和原厂 SRAM LEF 复查，但时序未闭合；
其他物理案例的边界及失败项见 `physical_validation.json`。目前没有任何分支的
整芯片流片 signoff 通过结论。

## CDG 物理手册与键合 pad

main 提供的 IO 用户手册 SHA256：
`49bc8634dc4ac6fd6cdda64d149fdf47b0ad44943f4b0eae3a80a6dc6daa19b8`。
其中要求在布线前放置 bonding PAD，并引用
`ICsprout_CMOS055_PAD_Libray_ReleaseNote_v1.1a.pdf`；当前 main 的文档资产中未找到该文件。
已有 PAD LEF/GDS 不能直接省略。比如 `PAD_P50_DUP_LINE_B` 的抽象 SIZE 为 30×119.5 µm，
实际 OBS 横向范围为 −6..36 µm；在连续 30 µm 的 IO pitch 上给每个 IO 简单叠放会造成重叠。
需要带间隔或合法交错的放置策略，并验证最终几何及封装要求。

用户已确认没有仓库以外的 PAD 使用说明、IR/EM 或封装供电资料。因此本轮以固定
PDK 仓库发布数据为边界继续实现和检查；引用但未发布的资料标记为缺失输入。
ECC 默认 `ics55_synthetic.tech` 是测试数据，不能用其结果宣称真实工艺 EMIR 通过。
几何探索、抽象连通检查和工具原生 signoff 状态分别记录，不补造工艺或封装数值。

`audit_padframe.py` 对 WDG post_floorplan 检查 360 个环单元的 VDD/VSS/VDDD/VSSD/POC
同层引脚边界接触：各网络都是一个闭合连通分量，电源 pad 数满足每边至少两组，
POC 只有一个驱动单元且没有交叉全局绑定。删除 POC、移除 POC 绑定、断开 filler 的
负向控制均能使审计失败。此为 LEF/DEF 抽象审计，不能替代 GDS LVS/ESD。

`diagnostics/propose_bondpads.py` 已根据 WDG 的实际环位置生成 95 个交错 PAD
提案（19 个信号、76 个电源/地）：49 个 `PAD_P55_DUP_LINE_STAG_B` 和 46 个
`PAD_P55_DUP_STAG_T`。ECC 自带 KLayout 检查全部 M4 landing 均被覆盖，
PAD 之间同层金属交叠为零。微型案例现已实际插入 19 个 PAD 并通过原生物理和时序
检查；七分支整芯片案例按相同几何审计流程接入各自 PAD，仍在运行。
提案审计不证明全部最小间距、IO 器件级连通、键合工艺或封装要求；
提案自身保持 `CDG_BONDING_PROPOSAL_NOT_SIGNOFF` 分类。

## 已发布规则与执行覆盖

main 的 `pv/DRC/` 提供 DRC 和天线 TVF deck，`pv/LVS/` 提供 LVS/ERC deck。
它们是已有输入，固定 ECC 的原生 LEF/DEF 检查没有执行这些 Calibre 格式规则。
因此全层 GDS DRC、密度、latch-up、器件级 LVS/ERC 等缺口属于工具执行/覆盖限制，
不属于没有 PDK 规则。详细分类和文件 SHA 见
[签核覆盖审计](signoff_coverage.json)。没有仓库外资料的约定不会把这一缺口改为通过。
