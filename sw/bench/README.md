# RV32 应用基准

运行 `python3 sim/rv32/benchmark.py --out build/rv32_soc/benchmark`。
脚本重建固件和仿真器，使用独立 Python 参考计算校验全部结果，并记录输入与产物摘要。

工作负载包括 SRAM/Flash 中的同一算术循环、条件分支、跨 SRAM 行的字读写、
乘法、无符号除法、连续 Flash 数据读及软件中断。算术循环的退休数须相同，
才能比较执行位置带来的开销。Flash 测试代码位于 `0x30020000`，数据位于
`0x30010000`；这些区域仅用于本基准镜像。

固件使用机器态 `mcycle` / `minstret`，UART 打印在计时区间之外。
报告包含调用和计数器读取开销；中断延迟包含软件 trap 入口，不能当作纯硬件响应拍数。
主机另记首次 UART 输出、全程序周期及 Flash 字数/命令数。
固定配置为 SYS 100 MHz、SPI 50 MHz、UART 除数 54、Flash 返回延迟 7 ns。

结果保存在指定目录的 `results.json` 和 `run.log`。SRAM 使用行为模型，
Flash 保持严格引脚时序检查；实际可用频率由对应工艺的 STA 单独验证。
