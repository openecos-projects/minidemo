# RV32 外设接入与回归

适用于当前 100 MHz SYS、50 MHz SPI、ICS55 9TSVT/CDG 配置。
[IP 开发流程](IP_WORKFLOW.md)规定先做独立验证和性能评估，再接入 SoC。
[架构地址表](RV32_PLAN.md)给出总体划分，机器可读清单在
[`ip_map.json`](../sim/rv32/ip_map.json)。该清单供验证和软件开发使用。
综合入口仍为 [SoC filelist](../rtl/rv32_soc.f)，总线译码由
[rv32_peripherals](../rtl/rv32_peripherals.sv) 实现。

## 资源分配

| 设备 | 基址 | 字节数 | PLIC ID | 局部空地址和只读写入 |
|---|---|---:|---|---|
| [UART](../ip/uart/README.md) | 0x10000000 | 8 | 1 | 单字节，读写别名和 DLAB 分组，写 LSR/MSR 忽略 |
| [I²C](../ip/i2c/README.md) | 0x10001000 | 64 | 2 | 空读零，空写及只读写入忽略 |
| [GPIO](../ip/gpio/README.md) | 0x10002000 | 64 | 3 | 同 I²C |
| [GPTIMER](../ip/timer/README.md) | 0x10003000 | 64 | 4 | 同 I²C |
| [PWM](../ip/pwm/README.md) | 0x10004000 | 64 | 5 | 同 I²C |
| [WDG](../ip/wdg/README.md) | 0x10005000 | 64 | 无 | 非法偏移或写只读报错，未解锁的受保护写忽略 |
| [复位管理](WDG_INTEGRATION.md) | 0x10006000 | 64 | 无 | 非法偏移、写 ID 和错误复位口令报错 |
| [PLIC](../ip/plic/README.md) | 0x0c000000 | 64 MiB | 汇聚 | 未定义地址和写 pending 报错，ID 0 保留 |
| 机器定时器和软件中断 | 0x02000000 | 20 | 直达核 | 仅五个对齐字 |
| [SPI Flash](../ip/spi_fast/README.md) | 0x30000000 | 16 MiB | 无 | 读和取指，写入报错 |

0x10007000 是按 4 KiB 间隔排列的下一个候选基址。实际窗口按寄存器数量确定，
64 字节窗口外的同页地址不可镜像。PLIC 可选 ID 6..31，0 和 1..5 不可重用。
上述候选在 RTL 中均未分配。若 IP 需要主端口、DMA 或独立时钟，应单独设计仲裁、
存储一致性与跨域握手，当前接入口面向从设备。

### 清单字段

- `ports` 的键与桥内 `<key>_select` 及实例名匹配。机器定时器与复位寄存器在桥内实现。
  `base` 为十六进制字符串，`size` 为实际字节数，`firmware` 与整机 C 指针宏同名。
  `irq` 对应 `<key>_irq`。无中断时省略。新设备先确认地址、引脚和中断均无冲突。
- `registers` 从零起按 `width/8` 顺排，默认 32 位。间断偏移使用 `sparse`，
  键为字节偏移。PLIC 优先级数组由 `priority_ids` 展开。每项写作 `NAME:mode`。
  `rw/ro/wo` 表示读写、只读、只写，`rc` 表示读清，`w1c` 表示写一清除。
  `banked/claim/keyed/reset_key/ignore` 对应 UART 分组、领取与完成、密钥保护、
  复位命令和保留字。位定义、复位值、副作用及并发优先级以各 IP 契约为准。
- `holes` 为 `error` 或 `ignore`，同时描述该设备对写只读寄存器的处理。
  协议特例在 [向量生成器](../sim/rv32/ip_contract.py) 中单独验证。
- 生成的 `ip_map.h` 可由新测试固件通过 include 路径引用。
  `RV32_GPIO_BASE + RV32_GPIO_PADIN_OFFSET` 是字节地址，
  `RV32_GPIO_IRQ` 是 ID，`RV32_PIN_PWM_OUT_0` 是引脚序号。现有启动镜像保持原样。

## 总线、中断与复位约定

1. [I/D 仲裁](../rtl/rv32_bus_arb.sv)按目标独立轮询。两段 SRAM、ROM 和外设桥各有独立目标。
   请求等待时保持有效和内容稳定。桥一次接收一个请求，握手时锁存地址、写数据及掩码。
2. 普通 MMIO 仅接受非取指、4 字节对齐且掩码为 0xf 的事务。
   写用 `req_wstrb`，读用 `req_rmask`。UART 以单热掩码选字节，读字节复制到各 lane。
   非法请求直接进入错误响应。实现中须同时更新请求判定、选择寄存器、启动条件、
   ready、读数据及错误返回，检查功能通过后再进行性能比较。
3. 选中后先 SETUP，下一拍 ACCESS，等待 PREADY。寄存器副作用以有效传输完成为准。
   返回数据与错误在 RESPONSE 等待期间稳定，响应握手后回到 IDLE。复位取消未完成请求。
   普通从设备使用 SYS 上升沿，低有效复位接 `!reset`。外部输入先同步，脉冲跨域须另定握手。
4. PLIC 输入接已同步的高有效事件状态。外部通知寄存一拍，软件可领取到 0。
   非零时先清源后 complete。读清与新事件同拍的优先级须由单元测试覆盖。
   `mtime` 和 `msip` 直达 CPU。WDG 超时走复位管理器。
5. 冷复位及暖复位均回到 Boot ROM。软件复位口令为 `0x52535421`。
   [复位控制器](../ip/wdg/rtl/ecos_reset_ctrl.sv)默认保持 16 拍，暖复位保留原因。
   新外设须定义复位时输出电平、IRQ、在途操作和保留状态。

## GPIO / PINMUX

| GPIO | ALT0 输出 | ALT1 输出 | 附加输入 |
|---|---|---|---|
| 0 | UART TX | 机器定时器 IRQ | 启动时高电平选择 UART 恢复 |
| 1..4 | 未驱动 | PWM0..3 | 无 |
| 5 | 未驱动 | 未驱动 | WDG 外部 tick |
| 6 | 未驱动 | 未驱动 | GPTIMER 外部 tick |
| 7 | 未驱动 | 未驱动 | GPTIMER 捕获 |

复位时八路都是普通 GPIO 输入。IOFCFG=1 使能备用功能，PINMUX 选择输出。
备用输入仅由 IOFCFG 门控。GPIO0 的启动采样走普通输入。当前有 10 个未驱动的
备用输出选择，八个引脚都已有用途，不能将 10 个选择计为可同时使用的物理引脚。
分配新功能时同步检查方向、共享输入、启动电平和固件复用时序。

## 执行检查

在根目录加载 [工具环境](SETUP.md)。使用新的运行名，失败输出保留。
基本检查使用 Icarus 和 VVP，系统选项另需 Verilator 和 RISC-V 工具链。

```bash
source .local/pdk-main.env
python3 -B sim/rv32/ip_check_test.py
python3 -B sim/rv32/ip_check.py --run ip_smoke_01
python3 -B sim/rv32/ip_check.py --run ip_system_01 --unit bootrom --system
```

- 基本检查核对地址重叠、寄存器宽度、固件基址、链接布局和启动指针，
  根据清单驱动实际桥，检查译码、字节 lane、非法读写、孔洞、背压、复位打断、
  部分写后读回、软件复位口令和接线。测试台强制各 IRQ 和备用输出以隔离连线错误。
  真实中断触发、位语义、CDC 和性能仍由专项验证负责。
- `--unit <name>` 先调用 `ip/<name>/sim/unit.py --out <独立目录>`。
  新 IP 可实现该接口，退出码为零并写 `results.json`，其中 `status` 为 `PASS`，
  `tests` 记录非空用例与证据。Boot ROM 示例同时传入复核过的固件。
  现有采用其他入口的 IP 沿用各自独立测试命令。
- `--system` 重建 ROM 并核对内容，运行三个真实互连种子及八项应用基准。
  `build/runs/<run>/ip_check/results.json` 包含源码摘要、日志索引、周期和退休数差值。
  性能对照使用版本化验收数据中的相同测试镜像和时钟。变化保留实际差值供评审。
  这些检查用于集成开发。新硬件版本的验收范围见[主线验证](MAINLINE_VALIDATION.md)。

## 读取已有性能和面积报告

```bash
p=build/runs/pre_ip9t_02_checked/functional/ppa
python3 -B sim/rv32/ip_metrics.py standalone "$p/latency_1/results.json" "$p/latency_2/results.json"
# 将 candidate_report 指向新报告后再比较内部布线
python3 -B sim/rv32/ip_metrics.py route backend/ics55_main/results.json "${candidate_report:?}"
```

`candidate_report` 指向待比较的内部 SoC 实现报告，格式同版本化结果。只对照相同库、
工具、PDK、SDC、RC 模型及五个 10 ns 库角。125/150 MHz 探索不纳入差值。
独立评估支持 Boot ROM 的原生目录，或包含以下字段的 JSON 报告。两种输入都需要对应的评估数据。

- `configuration` 含 `top`、`period_ns`、`pdk_commit`、`library_sha256`、
  `tool_sha256`、`constraints_sha256`。两侧须一致。
- `area_um2`、`cells` 和 `views`。每个视图包含 `corner`、`setup_ns`、`hold_ns`、
  `violations`。缺角、重复或环境不一致会停止比较。正差值表示候选数值更大。
  功耗缺数据时标为 `NOT_MEASURED`。报告比较保留违例，仅生成差值，不授予验收状态。

## 与 bus 项目的复用边界

`open_axi_interconnect` 中可复用目录划分、provider 清单、软件探针和生成器测试思路。
具体比较 `soc/catalog/peripherals/pulp_apb_gpio.yaml` 与
`rtl/platform/providers/ocn_pulp_gpio_provider.sv`，该 provider 使用 APB3、
4 KiB 地址池、0x38 以下对齐寄存器和脉冲保持，0x24 读操作清除保持状态。
本项目 GPIO 译码 64 字节、0x18 读清、0x24 读无副作用且写一清除，IRQ 为保持电平。
直接替换会改变驱动语义。若以后接入生成框架，应单独注册 ECOS provider 和源文件集合，
由适配器限制访问宽度、传递错误、输出电平 IRQ，并用同一套固件和错误事务对照。
当前实现无外部 bus 仓库依赖。
