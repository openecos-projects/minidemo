# ECC 运行快照

采集时间：2026-12-07T09:21:50.971008+00:00。此表是阶段状态，不是签核通过报告。

| 案例 | 工作区 | 源版本 | 状态 | 当前/失败阶段 |
|---|---|---|---|---|
| base/chip-contract-100 | full | 63d5fef0 | INCOMPLETE | cts |
| base/core-aligned-pg-m4-100 | full | 32057efe | RUNNING | placement |
| base/core-clock-input-100 | cts-layer34 | 32057efe | INCOMPLETE | cts |
| base/core-clock-input-100 | full | 32057efe | INCOMPLETE | cts |
| gpio/chip-contract-100 | full | f6bebc41 | RUNNING | placement |
| gpio/core-aligned-pg-m4-100 | full | dbdd6033 | RUNNING | synthesis |
| gpio/core-clock-input-100 | full | dbdd6033 | INCOMPLETE | cts |
| i2c/chip-contract-100 | full | 1f0e51f9 | RUNNING | cts |
| i2c/core-aligned-pg-m4-100 | full | 38373e59 | RUNNING | synthesis |
| i2c/core-clock-input-100 | full | 38373e59 | INCOMPLETE | cts |
| plic/core-aligned-pg-m4-100 | full | 63e7ca1e | RUNNING | synthesis |
| plic/core-clock-input-100 | full | 63e7ca1e | INCOMPLETE | cts |
| pwm/chip-contract-100 | full | 25aba3ed | RUNNING | placement |
| pwm/core-aligned-pg-m4-100 | — | 3de11c7d | NOT_STARTED_OR_CREATION_FAILED | — |
| pwm/core-clock-input-100 | full | 3de11c7d | RUNNING | cts |
| timer/chip-contract-100 | full | 07a5a66b | RUNNING | placement |
| timer/core-aligned-pg-m4-100 | full | cff83529 | RUNNING | synthesis |
| timer/core-clock-input-100 | full | cff83529 | INCOMPLETE | cts |
| wdg/chip-cdg-100 | full | 2999559b | INCOMPLETE | cts |
| wdg/chip-contract-100 | full | 09220c01 | INCOMPLETE | cts |
| wdg/chip-static-modes-100 | full | e0e1987a | INCOMPLETE | cts |
| wdg/core-aligned-pg-m4-100 | full | 2de554b2 | RUNNING | placement |
| wdg/core-baseline-100 | — | 2de554b2 | NOT_STARTED_OR_CREATION_FAILED | — |
| wdg/core-clock-input-100 | cts-layer23 | 2de554b2 | INCOMPLETE | cts |
| wdg/core-clock-input-100 | full | 2de554b2 | INCOMPLETE | cts |
| wdg/core-contract-100 | clk-track-aligned | 2de554b2 | RUNNING | cts |
| wdg/core-contract-100 | full | 2de554b2 | INCOMPLETE | cts |
| wdg/core-contract-100-u32-p2 | full | 2de554b2 | INCOMPLETE | cts |
| wdg/core-five-field-100 | full | 2de554b2 | INCOMPLETE | placement |

原始命令、约束、日志和产物位于 `build/ecc/`；每个案例保留独立输入与工具哈希。
工具限制及后续处理见 [TOOL_FINDINGS.md](TOOL_FINDINGS.md)。
单 SRAM 微型案例属于诊断，单独记录在 JSON 的 diagnostics 中，不代替任何 SoC 分支。
