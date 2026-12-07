# CX55 OpenROAD 物理实现试跑

顶层为 `rv32_soc`，包含当前分支的 CPU、外设和 32 个真实 CX55 SRAM 宏。
使用综合原始映射网表，OpenROAD 根据实际位置重新插入缓冲和时钟树，
不沿用预布局 STA 修复网表里的缓冲数量作为物理实现结果。

## 运行

先加载本地环境，并完成当前 RTL 综合：

```sh
python3 sim/rv32/soc_synth.py
python3 backend/physical/run.py --tag current --period 10
python3 backend/physical/audit.py --tag current
```

所需环境变量：`OPENROAD`、`CX55_TECH_LEF`、`CX55_STD_LEF`、`CX55_CAP_TABLE`，
以及已有的 `CX55_STD_LIB_DIR`。SRAM LEF/Liberty 从项目 `lib/sram` 获取。
本机路径仅保存在忽略的 `.local/env.sh`。工具、PDK、源、输入网表、脚本和 RC
转换摘要保存在 `build/physical/<tag>/inputs.json`，日志与产物摘要在 `results.json`。
`COMPLETE` 仅表示命令链完成。审计进一步核对源与产物摘要、零全局拥塞、
setup/hold 余量和报告中的电气违例，生成 `acceptance.json`；未闭合时返回失败。
即使 `PASS_GLOBAL_TRIAL`，也不表示详细布线 DRC 或工艺签核通过。已有输出目录不覆盖，
重新运行须指定新 tag。

初始边界为 1200×1200 µm，20 µm core margin；SRAM 按四列八行固定放置，
宏横向间距为 285 µm、纵向间距为 135 µm；全局布局密度目标为 0.35，并启用可布线性驱动布局。该尺寸是物理试验输入，不是已批准 die 尺寸。
执行全局布局、合法化、真实 CTS、setup/hold 修复、全局布线；`--detail` 继续详细布线。
可使用 `--density` 调整布局目标；`--route-iterations` 指定全局布线拥塞迭代预算，
默认 10 次。线长缓冲采用工具根据实际 RC 推导的设置。CTS 叶簇目标为 15 个 sink，
为负载匹配单元保留一个扇出位置；布线前检查 CTS 电气规则。
每次均保存实际配置及工具摘要。
主要输出包括阶段 ODB/DEF、网表、SDC、全局布线估计 SPEF 和详细布线 DRC 报告。

## 工艺输入与边界

- 标准单元采用 H7CR，SRAM 与标准单元均使用 TT。信号使用 MET2..T4M2，时钟 MET3..T4M2。
- 提供的 N551P6M 技术 LEF 含一个未定义 `MET1_POLY` via 引用；生成副本只移除
  未使用的模拟/poly `virtuosoDefaultTaper` NDR，保留全部信号层和 via 几何规则。
  原始库不修改，原始与适配文件均记录摘要。
- LEF 未提供线电容，脚本从工艺典型角 captbl 的 BASIC_CAP_TABLE 按线宽和间距插值
  Ctot，从 LEF 方阻计算单位长度电阻。用真实布线长度估算 RC，耦合折入总电容。
  这不等于受工艺认证的提取规则、耦合时序或 OCV 签核。
- 当前试跑针对内部 SoC；N55 IO 的 TT 预布局检查仍单独保留。该流程尚未建立完整
  IO/电源环、宏 PG 网格、tap/endcap/filler 完整策略、DFT/MBIST、IR/EM 和 DRC/LVS 签核。

OpenROAD 安装参考 [官方构建说明](https://github.com/The-OpenROAD-Project/OpenROAD/blob/master/docs/user/Build.md)。
本次工具为 `v2.0-17598-ga008522d8`，采用官方说明链接的 Ubuntu 22.04 预编译包。
后续工具升级或工艺输入变化均须重新生成结果。
