# GPIO IO 时序

GPIO 使用 CDG `PDBSDU`：IE=1、OE=enable、A=data、ST=0、S2:S1:S0=011、PU=PD=0。
输出数据和使能分别约束，输出时接收器保持开启。GPIO 外部负载预算为 0.5 pF。
数字测试检查实际包装，入口见 [IO 说明](../lib/README.md)。
匹配 CDG 的端点审计、五角时序及物理实现是后续开发项。
