# CX55 OpenROAD 物理实现试跑

本目录提供 H7CR 内部 SoC 的 OpenROAD 实现流程。
该流程评估内部 SoC 的 H7CR 配置，不包含信号 pad；9T/CDG 使用 [对应入口](../ics55_main/README.md)。

顶层为 `rv32_soc`，包含当前分支的 CPU、外设、32 个 CX55 SRAM 宏和 1 个生成的 Boot ROM 宏。
使用综合原始映射网表，OpenROAD 根据实际位置重新插入缓冲和时钟树，
不沿用预布局 STA 修复网表里的缓冲数量作为物理实现结果。

## 运行

先加载本地环境，并完成当前 RTL 综合：

```sh
python3 sim/rv32/soc_synth.py
python3 backend/physical/run.py --tag current --period 10 --route-iterations 50
python3 backend/physical/audit.py --tag current
python3 backend/physical/sweep.py --tag current
python3 backend/physical/detail.py --parent current --tag current_detail
python3 backend/physical/equivalence.py --gold build/physical/current/input.v \
  --netlist build/physical/current_detail/routed.v \
  --out build/physical/current_detail/equivalence
python3 backend/physical/post_route.py --tag current_detail
python3 backend/physical/audit_detail.py --tag current_detail
```

所需环境变量：`OPENROAD`、`CX55_TECH_LEF`、`CX55_STD_LEF`、`CX55_CAP_TABLE`，
以及已有的 `CX55_STD_LIB_DIR`。SRAM 和 ROM 的 LEF、Liberty 从 `lib/sram` 和 `lib/rom` 获取。
可用 `--synthesis <目录>` 选择独立的 H7CR 综合输出。链接及恢复均检查 32 个 SRAM 和 1 个 ROM，
结构网表移除内部 wire 的 signed 修饰并由 Yosys 逐位核对连接。
ROM 固定在 (40, 1100) µm。估算时序与布线重载使用相同的 ROM TT 库。
本机路径仅保存在忽略的 `.local/env.sh`。工具、PDK、源、输入网表、脚本和 RC
转换摘要保存在 `build/physical/<tag>/inputs.json`，日志与产物摘要在 `results.json`。
`COMPLETE` 仅表示命令链完成。审计进一步核对源与产物摘要、零全局拥塞、
setup/hold 余量和报告中的电气违例，生成 `acceptance.json`；未闭合时返回失败。
即使 `PASS_GLOBAL_TRIAL`，也不表示详细布线 DRC 或工艺签核通过。已有输出目录不覆盖，
重新运行须指定新 tag。

初始边界为 1200×1200 µm，20 µm core margin；SRAM 按四列八行固定放置，
宏横向间距为 285 µm、纵向间距为 135 µm；全局布局密度目标为 0.35，并启用可布线性驱动布局。该尺寸是物理试验输入，不是已批准 die 尺寸。
执行全局布局、合法化、真实 CTS、setup/hold 修复、全局布线；详细布线使用独立
`detail.py` 入口，其中包含 CX55 引脚访问和常量连接处理。
可使用 `--density` 调整布局目标；`--route-iterations` 指定全局布线拥塞迭代预算，
建议使用 50 次（`--route-iterations 50`）；默认快速试跑为 10 次。线长缓冲采用工具根据实际 RC 推导的设置。CTS 叶簇目标为 15 个 sink，
为负载匹配单元保留一个扇出位置；布线前检查 CTS 电气规则。
每次均保存实际配置及工具摘要。合法化后重新估计寄生，驱动修复预留 5% slew/cap 余量。

调整 CTS 或路由时，可用 `--resume-placed <原 tag>` 从已生成布局继续。
入口核对原布局产物、RTL/网表、库/SDC/RC 输入、周期、密度和工具摘要；
续跑记录输入布局的 ODB 摘要及各阶段依赖；每个结果按自己的输入单独验收。
主要输出包括阶段 ODB/DEF、网表、SDC、全局布线估计 SPEF 和详细布线 DRC 报告。

## 工艺输入与边界

- 标准单元采用 H7CR，SRAM、ROM 与标准单元均使用 TT。信号使用 MET2..T4M2，时钟 MET3..T4M2。
- 提供的 N551P6M 技术 LEF 含一个未定义 `MET1_POLY` via 引用；生成副本只移除
  未使用的模拟/poly `virtuosoDefaultTaper` NDR，保留全部信号层和 via 几何规则。
  原始库不修改，原始与适配文件均记录摘要。
- LEF 未提供线电容，脚本从工艺典型角 captbl 的 BASIC_CAP_TABLE 按线宽和间距插值
  Ctot，从 LEF 方阻计算单位长度电阻。用全局布线拓扑与长度估算 RC，耦合折入总电容。
  这不等于受工艺认证的提取规则、耦合时序或 OCV 签核。
- 实现边界为内部 SoC。该流程尚未建立完整
  IO/电源环、宏 PG 网格、tap/endcap/filler 完整策略、DFT/MBIST、IR/EM 和 DRC/LVS 签核。

OpenROAD 安装参考 [官方构建说明](https://github.com/The-OpenROAD-Project/OpenROAD/blob/master/docs/user/Build.md)。
固定工具为 `v2.0-17598-ga008522d8`，采用官方说明链接的 Ubuntu 22.04 预编译包。
后续工具升级或工艺输入变化均须重新生成结果。

全局布线后重新估计寄生并修复电气规则，随后增量重布线。自动驱动修复仍未处理的
输出负载通过非反相 BUFX8 隔离：原驱动连接新增短网和缓冲输入，缓冲输出继续驱动
原网络的全部负载。只处理报告中的实际输出 pin，禁止在此步骤修改时钟网络。
每轮重新合法化、检查 setup/hold 与拥塞，最后审计原始电气报告；不能把流程结束
或单纯零拥塞作为通过。物理网表须通过下面的逻辑等价检查；该检查不替代 SDF/签核验证。

寄生回读与频率扫描由 `sweep.py` 独立运行，传播全部 SYS/SPI 时钟，任何库、引脚或
SPEF 回读警告均导致失败。此固定 OpenROAD 版本的估计 SPEF 声明 `:` 引脚分隔符，
但实际导出 `instance/pin`；脚本仅在副本中修正 pin 分隔符，保持原 RC 数值和原始
文件，记录转换计数及摘要。扫描结果位于该 tag 的 `sweep/results.json`。

## WDG 配置的独立物理结果

下列数据限于不含 Boot ROM 的 WDG 配置。含 ROM 设计须单独运行和审核。

内部 `rv32_soc` 已完成布局、CTS、全局布线、详细布线、最终网表逻辑等价和
估算 RC 时序检查。结果目录为 `build/physical/wdg_detail_checked/`。
**独立 DRC 尚未闭合：总验收为 `NOT_CLOSED`，不能宣称 DRC clean。**

| 检查项 | WDG 配置结果 |
|---|---|
| 详细布线器最终 DRC | 0 |
| 重新加载 ODB 后全设计 DRC | 18 个 Metal Spacing：MET1 15 个、MET2 3 个 |
| 多端网络漏布线 | 0；48,212 个网络有走线 |
| 空网络/单端网络 | 790；逐网检查后确认无连接需求 |
| 最终物理网表等价 | 通过，含 5 类错误注入负向检查 |
| TT 名义 RC setup/hold/电气规则 | 100、125、150 MHz 均通过 |

独立 DRC 残留见 `post_route/drc.rpt`，含全部网络与坐标。布线前数据库的独立
DRC 为零，因此没有将残留豁免为库固有问题。定点拆除相关网络并增量重布线后
仍存在上述 18 个标记；局部路由检查与全设计检查的差异尚待进一步定位。
报告保留残留，不放宽间距、不忽略障碍物、不把路由器零统计替代独立检查。

| SYS / SPI | setup 余量 | hold 余量 | 电气违例 |
|---|---:|---:|---:|
| 100 / 50 MHz | +3.6597 ns | +0.0480 ns | 0 |
| 125 / 62.5 MHz | +2.2987 ns | +0.0480 ns | 0 |
| 150 / 75 MHz | +0.9654 ns | +0.0480 ns | 0 |

时序在详细布线数据库上检查，但互连沿用全局布线 RC 估算，**未做寄生提取**。
R/C 各增加 25% 的敏感性检查中，125 MHz setup 为 +2.2042 ns、hold 为
+0.0523 ns，但出现 125 条 slew、59 条 cap 违例报告项。该扰动检查不通过，
不能据名义时序外推详细寄生或全角裕量。开发推荐仍为 SYS 125 MHz，
150 MHz 为探索配置；48 ps hold 余量尚未经提取与 OCV 验证。

最终网表有 47,850 个实例，包括 32 个 SRAM；工具报告实例面积约
622,412 µm²（0.622412 mm²）。详细信号线长约 2,452,751.44 µm。
等价检查覆盖 35,005 个非透明单元切点以及全部 SRAM 端口，新增的 2,078 个
缓冲/反相/tie 等透明单元按实际库函数消去，五类错误注入均被检出。
最终逻辑网表与详细布线前修复网表逐字节相同。

边界为 1200×1200 µm，SRAM 宏保持四列八行固定位置。
以上实例数和物理修复方式与预布局人工缓冲网表不同，不能把差值解释成 RTL
面积缩减，也不能把实例面积等同于 die 面积。
评估范围止于内部 SoC 信号布线与估算 RC 时序，尚不包含 IO/PG、SDF、
完整 PVT/OCV、foundry DRC/LVS 或寄生提取。

交付入口：`routed.odb`、`routed.def`、`routed.v`、`equivalence/results.json`、
`post_route/results.json`、`post_route/drc.rpt`、`acceptance.json`。
验收核对源、库、工具及产物摘要；生成文件不进入 Git。

## 详细布线与不提取 RC 的检查方式

`detail.py` 从已审计的全局布线数据库开始，保留独立输入摘要和失败记录。
将逻辑常量的每个负载接到库中真实 `TIEHIH7R/Z` 或 `TIELOH7R/Z`，
不把 SRAM 配置或寄存器常量输入当作已经完成的 PG 连接。全局阶段保留的
`one_`/`zero_` 是逻辑常量占位，不能直接用作最终物理网表。

引脚访问采用技术 LEF 的 `MET2_MET1` 生成规则：0.09 µm 方形 cut，
MET1 的长/短边 enclosure 为 0.04/0 µm，MET2 为 0.04/0.005 µm。
补齐合法的横纵方向组合，保持原始库和间距规则。MET1 via 限制在引脚内；无法满足该访问模式的单元采用同库同逻辑的驱动档位，
映射表位于 `detail_strict.tcl`，包含 MUX2、DFFRQ、AOI33、NAND4、NOR3B 和 OAI221。
随后重新合法化、修复电气规则和布线。

`equivalence.py` 使用 Liberty 实际布尔函数，对原始映射网表和最终物理网表
逐单元核对组合功能、寄存器/锁存器控制和连接。缓冲、反相器和常量按其实际
函数消去，全部 SRAM 和 ROM 端口逐位检查。新增非透明逻辑、多驱动、未驱动网及不支持
的模型直接失败。SRAM 与 ROM 内部作为相同宏假设，不证明宏内部实现。
检查器必须检出寄存器数据、时钟、SRAM 配置、ROM 地址、tie 极性和顶层输出六类错误注入。

`post_route.py` 重新加载最终 ODB，检查连通性、详细线长和完整设计的路由 DRC。
无走线网络必须至多一个端点，否则失败；不能把无用网线长警告与真实漏布线混淆。
未布线数据库作为负向对照，必须被判定为未完成布线。
时序使用该实现详细布线前保存的全局布线 RC 估算，传播 SYS/SPI 时钟。
不调用寄生提取工具，也不声称这些 RC 来自详细金属几何。额外将 R 和 C 各放大
25% 的结果只用于敏感性分析，并非工艺保守角或详细寄生的上界。
这是“详细布线网表上的估算 RC 时序检查”，不是提取后的签核时序。

DRC 范围为 OpenROAD 支持的 LEF 信号布线规则。当前版本会提示跳过部分缺少
CUTCLASS 的 LEF58_ENCLOSURE 属性，报告须保留这些警告。零路由 DRC 不能据此
外推为 foundry DRC clean，也不覆盖尚未集成的 IO/PG、filler/tap、密度和天线规则。
参考 [OpenROAD 详细布线文档](https://openroad.readthedocs.io/en/latest/main/openroad/drt/README.html)
及 [寄生估算说明](https://openroad.readthedocs.io/en/latest/main/openroad/est/README.html)。

独立 DRC 有残留时，可保留父结果并定点增量修复：

```sh
python3 backend/physical/repair_detail.py --parent current_detail --tag current_repair \
  --drc build/physical/current_detail/post_route/drc.rpt
python3 backend/physical/equivalence.py --gold build/physical/current/input.v \
  --netlist build/physical/current_repair/routed.v \
  --out build/physical/current_repair/equivalence
python3 backend/physical/post_route.py --tag current_repair
python3 backend/physical/audit_detail.py --tag current_repair
```

每个结果目录只运行一次；修复后重新执行检查。`NOT_CLOSED` 返回非零是验收
拒绝残留的预期行为，不能通过修改报告或删除标记使其通过。
