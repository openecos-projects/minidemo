# ECC 运行快照

采集时间：2026-12-07T08:54:02.773698+00:00。此表是阶段状态，不是签核通过报告。

| 案例 | 工作区 | 源版本 | 状态 | 当前/失败阶段 |
|---|---|---|---|---|
| base/chip-contract-100 | full | 63d5fef0 | RUNNING | diff_opt |
| base/core-clock-input-100 | cts-layer34 | 32057efe | INCOMPLETE | cts |
| base/core-clock-input-100 | full | 32057efe | INCOMPLETE | cts |
| gpio/core-clock-input-100 | full | dbdd6033 | RUNNING | pre_floorplan |
| i2c/core-clock-input-100 | full | 38373e59 | INCOMPLETE | cts |
| plic/core-clock-input-100 | full | 63e7ca1e | RUNNING | cts |
| pwm/core-clock-input-100 | full | 3de11c7d | RUNNING | pre_floorplan |
| timer/core-clock-input-100 | full | cff83529 | RUNNING | synthesis |
| wdg/chip-cdg-100 | full | 2999559b | INCOMPLETE | cts |
| wdg/chip-contract-100 | full | 09220c01 | INCOMPLETE | cts |
| wdg/chip-static-modes-100 | full | e0e1987a | RUNNING | synthesis |
| wdg/core-baseline-100 | — | 2de554b2 | NOT_STARTED_OR_CREATION_FAILED | — |
| wdg/core-clock-input-100 | cts-layer23 | 2de554b2 | INCOMPLETE | cts |
| wdg/core-clock-input-100 | full | 2de554b2 | INCOMPLETE | cts |
| wdg/core-contract-100 | full | 2de554b2 | INCOMPLETE | cts |
| wdg/core-contract-100-u32-p2 | full | 2de554b2 | INCOMPLETE | cts |
| wdg/core-five-field-100 | full | 2de554b2 | INCOMPLETE | placement |

原始命令、约束、日志和产物位于 `build/ecc/`；每个案例保留独立输入与工具哈希。
工具限制及后续处理见 [TOOL_FINDINGS.md](TOOL_FINDINGS.md)。
单 SRAM 微型案例属于诊断，单独记录在 JSON 的 diagnostics 中，不代替任何 SoC 分支。
