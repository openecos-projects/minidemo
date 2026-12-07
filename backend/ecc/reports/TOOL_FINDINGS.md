# ECC 输入与工具问题记录

绑定安装：`toolchain.lock.json` 中的 `v0.1.0-nightly.20261207`。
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

## 检查结果的解释

首轮失败时 `signoff inspect` 返回命令成功，但实际状态为 `blocked`；
`signoff export` 拒绝缺少布线、DRC/LVS、STA、RCX 等证据的包。报告保留两者原文。
完整 signoff 检查范围、天线覆盖、LVS 的比较边界和 foundry DRC 规则覆盖仍在审计。
