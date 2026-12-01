# SoC集成配置

当前配置和验证结果见 [REPORT.md](REPORT.md)。此目录使用独立顶层；
根目录 `rtl/minidemo.sv` 默认采用与uart_opt配置一致的优化UART和spi_fast。

| 配置名 | UART | SPI/Flash | 顶层与编译定义 |
|---|---|---|---|
| all_oldip | old_ip uart_apb | old_ip spi_flash | rtl/minidemo.sv |
| baseline | old_ip uart_apb | spi_fast | rtl/minidemo.sv |
| uart_opt | uart_opt_uart_apb | spi_fast | rtl/minidemo.sv，OPTIMIZED_UART |
| general | uart_opt_uart_apb | spi_flash_ip | rtl/minidemo_general.sv，OPTIMIZED_UART |

配置名用于脚本选项和产物路径。四个配置均为同一CPU、无RAM/cache的最小SoC。
UART窗口0x10000000..7；Flash映射窗口0x30000000..0x30ffffff。
general还开放0x10000100..0x100001ff的Flash CSR，接受对齐LW/SW。
顶层只接CS0，IRQ未连接CPU。

## 运行与复现

从本目录执行：

```sh
make evaluate
make test
make report
```

`evaluate`执行映射、驱动/hold修复、七角SDC及频率边界检查；`test`运行RTL、
最终功能网表及顺序指令基准；`report`审核输入和产物哈希，生成当前参数说明。

单配置示例：

```sh
python3 evaluate.py general
python3 timing_limit.py general
python3 simulate.py general
python3 simulate.py general --gate
python3 evaluate_oldip.py
python3 timing_limit_oldip.py
python3 simulate_oldip.py all_oldip
python3 simulate_oldip.py all_oldip --gate
```

`report_four.py`审核全部配置；`report.py`审核baseline/uart_opt/general。
`benchmark_four.py`运行相同0/256条额外顺序指令镜像，将机器可读结果保存在build。
`make equivalence`尝试baseline/uart_opt/general的整机顺序等价，每配置限600秒；
没有完成证明的状态会明确记录，不能当作通过。

## 约束

baseline/uart_opt使用 `constraints/synthesis.sdc` 和 `constraints/sta.sdc`；
general使用 `general/constraints/`；all_oldip使用 `oldip/constraints/`。
每个SDC独立source。稳定寄存器实例名由映射脚本绑定，换网表必须核对集合。

all_oldip的SCK由SYS上升沿产生，MISO只有一个SYS周期的返回窗口；其SDC不能
与spi_fast交换。SDC默认100MHz用于时序检查，该点setup失败。50MHz检查时，
source前设置 `set SYS_PERIOD_NS 20.0`。保守运行配置为SYS50MHz/SCK25MHz。
其余配置推荐SYS100MHz/映射读SCK50MHz。general外部时序假定Mode0/MSB first，
其他模式或分频需要匹配的器件约束。

工具和CX55库路径见common.py。映射中的驱动单元升级按实际违例定位，并校验类型
及Liberty功能。脚本断言失败时应检查实际路径，不应删除检查继续发布结果。

## 证据

`build/manifest.json`绑定源文件、库、SDC、网表、仿真和已有独立IP验收结果。
`build/*/constraint_audit.json`只允许生成时钟输出、异步UART首级和常量D等已说明端点。
仿真模型在外部reset有效时允许取消当前读，正常协议和时序检查继续生效。
门级使用CX55功能模型，无SDF；整个流程无CTS、SPEF或实板签核。
