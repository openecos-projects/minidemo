# ECC 七分支当前进度

采集时间：2026-12-10T05:02:17.228792+00:00。各行选定工作区和源 SHA 见 JSON；不同布局实验不构成受控 PPA 对比。

| 分支 | 当前阶段 | 综合 / 含填充实例 | 填充后 DRC / 原厂宏复查 | LVS | LEC | STA 已有角报告 | 完整 STA setup / hold（ns） |
|---|---|---:|---|---|---|---|---|
| base | INCOMPLETE | 31370 / — | — / — | — | — | 0 / 17 | — / — |
| i2c | INCOMPLETE | 31762 / 207627 | 0 / 0 | 0 | proven | 17 / 17 | -2.644 / -1.158 |
| plic | INCOMPLETE | 33772 / 210780 | 89 / 89 | 6 | proven | 17 / 17 | -2.555 / -1.108 |
| gpio | INCOMPLETE | 34663 / 213355 | 94 / 94 | 6 | proven | 17 / 17 | -2.585 / -1.094 |
| timer | INTERRUPTED_NO_LIVE_PROCESS | 36674 / 217601 | 406 / 406 | 10 | proven | 0 / 17 | — / — |
| pwm | INTERRUPTED_NO_LIVE_PROCESS | 37466 / 219040 | 63 / 63 | 1 | proven | 0 / 17 | — / — |
| wdg | INCOMPLETE | 38616 / 221138 | 0 / 0 | 0 | proven | 17 / 17 | -2.487 / -1.049 |

— 表示该选定工作区没有可用的已完成阶段指标，不代表零违例。角报告数量只表示进度；完整 STA 还需原生覆盖检查。
所有分支均未获得可流片结论。I²C、PLIC、GPIO、TIMER、PWM、WDG 已观察到非保守 RC 回退，原生时序数值不能当作合格签核或 Fmax。物理 DRC/LVS 与器件级、工艺 deck 检查的范围不同。
base 的路由组件对照，以及 GPIO/Timer/PWM 的布线前检查不混入填充后 DRC 列。最新队列和分阶段工作见[资源管理](resource_management.json)，布局诊断见[评估说明](ASSESSMENT.md)。
原固定参数矩阵保留在[基线结果](branch_results.md)。ECC 报告与旧工具、旧 PDK 结果分别保存，不能直接作面积或频率提升比例。
