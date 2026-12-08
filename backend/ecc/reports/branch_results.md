# ECC 分支结果

采集时间：2026-12-08T05:18:51.786739+00:00。缺失数据用 — 表示，不代表零违例。
本表汇总选定整芯片案例，其他参数实验保留在 campaign_status.json 和原始目录。

| 分支 | 执行状态 | 综合实例数 | DRC / 原厂 LEF 复查 | LVS | LEC | setup / hold (ns) | slew / cap / fanout |
|---|---|---:|---|---|---|---|---|
| base | legalization | 31370 | — / — | — | — | — / — | — / — / — |
| i2c | timing_optimization | 31762 | — / — | — | — | — / — | — / — / — |
| plic | diff_sizing | 33772 | — / — | — | — | — / — | — / — / — |
| gpio | diff_sizing | 34663 | — / — | — | — | — / — | — / — / — |
| timer | diff_sizing | 36674 | — / — | — | — | — / — | — / — / — |
| pwm | diff_sizing | 37466 | — / — | — | — | — / — | — / — / — |
| wdg | timing_optimization | 38616 | — / — | — | — | — / — | — / — / — |

实例数包含综合时 SRAM 和信号 IO，不包含之后的物理填充单元。全部案例仍须审核原生 GDS、工艺规则覆盖和可靠性输入；此表不授予流片通过。
源、PDK、配置与证据哈希保存在同名 JSON；旧流程证据见 legacy_reference.json。
报告引用的原始文件按内容哈希保存快照，避免后续运行覆盖配置或阶段记录。
