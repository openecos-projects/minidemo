# GPIO IO 时序

GPIO 使用 CDG `PDBSDU`：IE=1，OE=enable，A=data，ST=0，S2:S1:S0=011，PU=PD=0。
输出使能和数据路径分别建立约束，输出时接收器保持开启。

9T/CDG 流程使用匹配的五角 IO 库，GPIO 负载为 0.5 pF，其他包外输出为 5 pF。
输入首级同步器按异步入口处理，后级继续检查。具体运行配置、未约束端点审计和结果见
[后端流程](../backend/ics55_main/README.md) 与 [结果](../backend/ics55_main/RESULTS.md)。

数字 IO 回归不包含驱动强度、电压阈值、外部 RC 或模拟亚稳态；板级与实际布线条件须单独核验。
