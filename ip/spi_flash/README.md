# 通用单线 SPI Flash IP

独立、可综合的APB4 IP，顶层为 `spi_flash_ip`。复制 `rtl/` 的三个文件即可集成；
不依赖minidemo的CPU、UART或MemBridge，RTL无PDK单元实例。

支持快速映射读、保持CS的顺序读、1..128bit全双工命令、Mode0..3、MSB/LSB、
独立TX/RX物理边沿、可编程分频、1..8路片选mask、自动/手动片选、读字节序和完成中断。
使用本文定义的ABI v2，软件须按此寄存器布局编写。命令不绑定单一Flash厂商；
已验证器件及准确范围见 [VALIDATION.md](VALIDATION.md)。不含Dual/Quad/DDR、DMA、
硬件WIP轮询、自动识别或cache。

## 接口和参数

APB4：`pclk/presetn`、32-bit `paddr/pwdata/prdata`、4-bit `pstrb`、
`psel/penable/pwrite/pready/pslverr`。SPI：`spi_sck/spi_mosi/spi_miso`、
低有效 `spi_cs_n[CS_COUNT-1:0]`；高有效完成中断 `irq`。
CS 未选中时 SCK 可能切换到下一通路的空闲电平；从设备必须以 CS 为准。

| 参数 | 默认 | 要求 |
|---|---:|---|
| FLASH_BASE | 0x30000000 | 4 字节对齐 |
| FLASH_BYTES | 0x01000000 | 非零、4 字节对齐，不溢出地址空间 |
| CSR_BASE | 0x10000000 | 256 字节对齐，与 Flash 窗口不重叠 |
| CS_COUNT | 2 | 1..8 |

Flash 串行地址 = APB 地址 − FLASH_BASE；映射读仅接受对齐的 32-bit 读取，
默认READ_ENDIAN=0时，首个串行字节放在 `prdata[7:0]`。映射写、未对齐、越界及非法 CSR 返回
`PSLVERR`。24-bit 地址模式只发低 24 位；窗口大于 16 MiB 时高地址会别名，
要访问更大容量应选 32-bit 地址并匹配器件的 4-byte 命令/地址模式。

`f_SCK = f_PCLK / (2*(DIV+1))`，DIV=0..255。映射读支持 mode 0..3/MSB first；
命令通路可用四种模式和两种位序。运行中不能改分频或片选。

命令 `edge override=0` 时，mode 0..3 使用标准 CPOL/CPHA 边沿。置位后，
CPOL、TX_NEGEDGE、RX_NEGEDGE 分别指定空闲电平及 MOSI 更新/MISO 采样的物理
边沿。ASS=1且KEEP_CS=0时，在命令结束后自动撤销
片选；ASS=0 保持选择，直到 CONTROL.RELEASE。片选 mask 可同时选择多个器件，
用于广播选择。ASS=0 时配置 mask 在空闲期间也保持有效；映射读
会被拒绝，释放命令后才恢复映射访问。0x10的索引字段提供单选快捷配置。
空闲手动选择先稳定时钟、再拉低 CS，配置后预留 6 个 PCLK；尚未 START 也可
RELEASE。释放时保留原时钟归属直到外部 CS 已拉高，避免不同 CPOL 交接时多出边沿。
共享 MISO 时广播应只用于允许同时选中的器件/命令；控制器不仲裁多个从机的输出。

复位异步置入、同步释放，需要 PCLK 持续运行。内部保留 8 级同步流水和
255 拍恢复计数，正/负沿引擎分别同步释放，再经片选恢复间隔允许请求；软件应等待 STATUS.MAP_BUSY=0，
不要假设复位撤销后立即可访问。恢复计数覆盖最大命令分频下的高电平脉冲，
并确保上电门级未知状态能确定收敛。传输中复位会丢弃该次操作的控制器结果；
已经送给 Flash 的编程/擦除命令可能继续执行，软件必须重新查询器件状态。

## 寄存器（相对 CSR_BASE）

所有寄存器 32 位对齐；配置和 TX 写支持 PSTRB。保留位必须为零。
非法写返回错误且不改变目标寄存器，并置位 STATUS.ERROR。

| 偏移 | 名称 | 内容 |
|---:|---|---|
| 0x00 | ID（RO） | 0x53460200：ABI v2 |
| 0x04 | STATUS | bit0 CMD_BUSY；bit1 MAP_BUSY；bit2 DONE；bit3 ERROR；bit4 HELD；bit5 CMD_OWNER；DONE/ERROR 写 1 清除 |
| 0x08 | READ_CFG | bit0 enable；bit1 address32；bit2 stream；[5:4] SPI mode；[15:8] opcode；[23:16] dummy；默认 0x00080B05 |
| 0x0C | TIMING | [7:0] map DIV；[15:8] command DIV；[23:16] CS 高电平 PCLK 拍数（5..255）；默认 0x00080100 |
| 0x10 | CS_SELECT | [7:0] 映射读 CS 索引；[15:8] 命令 CS 索引；默认均为 0 |
| 0x14 | CMD_CFG | [7:0] 位数 1..128（0=128）；[9:8] mode；bit10 LSB first；bit11 keep CS；bit12 IRQ；bit13 edge override；bit14 CPOL；bit15 TX_NEGEDGE；bit16 RX_NEGEDGE；bit17 ASS/自动 CS；默认 0x00020008 |
| 0x18 | CONTROL（WO） | bit0 START 或 bit1 RELEASE，二者不能同时置位 |
| 0x1C | CAPABILITIES（RO） | [7:0] 实际 CS_COUNT；[15:8] 最大分段位数 128；[31:16]=2 功能版本 |
| 0x20..0x2C | TX0..TX3 | 128-bit 发送数据，TX0 是最低 32 位 |
| 0x30..0x3C | RX0..RX3（RO） | 128-bit 接收数据，RX0 是最低 32 位；CMD_BUSY 时禁止读 |
| 0x40 | MAP_CS_MASK | 低 CS_COUNT 位映射读 CS mask；允许广播选择；默认 1 |
| 0x44 | CMD_CS_MASK | 低 CS_COUNT 位命令 CS mask；允许广播选择；默认 1 |
| 0x48 | READ_ENDIAN | bit0=1 时所有 APB PRDATA 字节序反转，包括映射数据 |
| 0x4C | IRQ_CFG | bit0=1 时任一 APB 应答清 IRQ；默认 0，DONE W1C 清中断 |

数据右对齐在低 N 位：MSB first 发送 `TX[N-1]` 到 `TX[0]`；LSB first 相反。
RX 也右对齐；未使用的高位为 0。Flash 尚未驱动 MISO 的命令/地址阶段接收到的
位无意义，只读取有效的数据字段。DONE 是每段完成，不代表 Flash 内部操作结束；
WIP/WEL 由软件查询。命令完成且 IRQ_ENABLE=1 时置 IRQ，清 DONE 或启动下段时
清 IRQ；IRQ_CFG=1 时任意 APB 应答也清 IRQ，但保留 DONE。完成与应答同时发生时
完成置位优先。READ_ENDIAN 仅影响读数据，所有 CSR 的写位位置、PSTRB 不变。

MAP_BUSY 表示映射通路暂不可用/正在传输，包含交接及命令期间；**它不是 Flash
芯片的 WIP**。顺序读之间保留 CS，但 MAP_BUSY 可为 0，此时允许命令接管。
ASS=0 的空闲手动选择另行阻塞映射访问，此时不能只凭 MAP_BUSY=0 发映射读。
配置写会关闭旧流并进入恢复间隔，之后再允许映射读。

## 使用顺序及设备适配

1. 复位后检查 ID，等待 MAP_BUSY=0。按 Flash 数据手册配置读命令、地址宽度、
   dummy、分频、CS 高电平最小时间；普通 0x03 读通常比 fast-read 的频率限制低。
2. 发命令：写 TX、CMD_CFG，写 CONTROL.START。控制器关闭映射流并安全接管
   引脚。等 DONE，再读 RX、清 DONE。普通命令结束后等 MAP_BUSY=0。
3. 长命令：每段设置 KEEP_CS=1，等 DONE 后写下一段；最后一段 KEEP_CS=0，
   或空闲保持期间写 RELEASE。保持期间允许修改长度、KEEP_CS 和 IRQ_EN，
   禁止修改 mode、位序、时钟、CS 和映射设置。
4. 编程/擦除：WREN → 查询 WEL → 完整命令 → 轮询 WIP，带超时。程序必须
   按页拆分；擦除地址必须按目标块对齐。`sw/` 提供这些流程及 N25Q128 示例配置。

命令拥有 SPI 期间的映射读直接报错，不会交叉插入另一个读命令。
因此操作 Flash 的代码、栈、中断入口应放 RAM 或其他存储器，访问必须互斥。
命令结束后器件还可能处于 WIP；控制器不会自动阻止软件读取忙芯片。

`sf_read()` 的示例采用没有 dummy 的普通读 opcode（N25Q profile 为 0x03）；
需要 fast read/SFDP/其他配置命令时使用 `sf_transfer()`，自行组合 header/dummy。
改变器件 4-byte 地址模式后，也要同步配置控制器。驱动的 poll_limit 是轮询次数，
应按系统时钟/调度和器件最长操作时间选择，不能把示例值当成毫秒单位。
需要 IO 内存屏障的 CPU，请覆盖 SF_MMIO_READ/WRITE；需要 OS 锁的系统在驱动外串行化。
示例 C 驱动使用默认读字节序、自动 CS 和四种标准命令模式；广播、独立边沿、
手动 CS、读字节序等扩展功能通过上述 CSR 直接配置。

## 验证与综合

从本目录运行：

```sh
make test         # Verilator lint、C 驱动与 RTL 联调、独立引脚模型
make acceptance   # 加上 CX55 综合、OpenSTA、门级及 N25Q 模型
```

RTL/驱动可以单独复制。验收默认复用 minidemo 中已有的 N25Q 模型、完整测试
镜像及 CX55 单元功能模型（它们不是本 IP 的综合依赖）。工具可用 IVERILOG、VVP、
VERILATOR、YOSYS、OPENSTA、CX55_LIB 指定。模型可用 N25Q_MODEL 指定，镜像默认在
`../../build/vendor_flash/data.vmf`，使用前需要已有完整 16 MiB 测试镜像。

`constraints/core.sdc` 是无多周期例外的保守核心时序筛查，检查正/负沿 PCLK 交叉。
**它不是完整板级 SPI 签核约束**：实际集成还需根据选用模式/分频、Flash tCLQV、
板线及 PAD 时延建立外部 SCK 时钟和 IO 约束，做 CTS、寄生提取、hold 修复。
综合与时序评估使用CX55，结果见 [VALIDATION.md](VALIDATION.md)。
`build/manifest.json` 记录 RTL、模型、测试镜像、CX55 功能模型、综合网表
和分析结果的 SHA-256，便于在其他工程复核这组结果。
