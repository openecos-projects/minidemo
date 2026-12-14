# 环境配置

RV32 使用 9TSVT 标准单元和 CDG IO；固定工艺输入及运行入口见 [工艺配置](PDK.md)。

命令从仓库根目录执行。脚本通过自身位置解析工程路径，不要求特定用户名或挂载点。

## 基础仿真

需要 Python 3、GNU Make、C++20 编译器、Verilator、Icarus Verilog，以及支持
RV32E/ILP32E 和 RV32IMC/ILP32 的 RISC-V GCC/binutils。验收工具版本记录在
[tools/rv32_environment.json](../tools/rv32_environment.json)。

```sh
mkdir -p .local
cp tools/env.example.sh .local/env.sh
# 编辑本机设置，再显式加载
. .local/env.sh
python3 tools/check_environment.py
make rv32-test rv32-lint
```

`.local/` 被 Git 忽略，构建脚本不会自动执行其中的配置。默认工具从 PATH 查找。

| 环境变量 | 用途 |
|---|---|
| CROSS_COMPILE | GCC/binutils 前缀，默认 riscv64-unknown-elf- |
| VERILATOR | Make 目标的 Verilator 命令 |
| IVERILOG、VVP | Icarus 编译器与运行器 |
| IVERILOG_BASE | 可选 Icarus 内部组件目录 |
| OPENSTA | OpenSTA 可执行文件 |
| OSS_CAD_SUITE_BIN | 同一套 Yosys/SBY/求解器的 bin 目录 |
| ICS55_PDK_ROOT | 固定提交的 icsprout55-pdk 根目录，供 RV32 的 9T/CDG 流程使用 |
| YOSYS、OPENSTA、OPENROAD | 9T/CDG 流程的综合、STA 和物理工具 |
| CX55_STD_LIB_DIR、CX55_STD_LIB | 独立 IP 的 H7CR 多角目录、单角 Liberty 覆盖 |
| MEMORY_COMPILER_URL | SRAM 编译服务地址 |

## 综合、STA 与形式验证

RV32 后端通过 `ICS55_PDK_ROOT` 直接读取固定 main 提交的标准单元、IO 和物理视图。
按 [9T/CDG 流程](../backend/ics55_main/README.md) 配置工具、资源限制并串行执行。
该流程对内部 SoC 和带 CDG 信号顶层分别进行五角预布局 STA，对内部 SoC 做物理实现。

独立 IP 的 H7CR 评估通过 `CX55_STD_LIB_DIR` 或 `CX55_STD_LIB` 指定匹配的库；
不能把该配置的频率与面积用作 9T/CDG 的结论。具体约束和输入见各 IP 文档。

形式验证使用配套的 Yosys、SBY、求解器及见证回放工具：

```sh
python3 tools/check_environment.py --formal
```

`OSS_CAD_SUITE_BIN` 未设置时从 PATH 中的 sby 定位工具。
固定参考模型及架构测试入口见 [核说明](../ip/rv32_core/README.md)、
[RVFI 说明](../ip/rv32_core/rvfi/README.md) 与 `tools/bootstrap_*.py`。
首次下载需要网络；缓存放在忽略的 `build/`。

## SRAM

主线使用已保存于 `lib/sram/` 的 512×32 宏。包装回归可直接使用该模型：

```sh
python3 ip/sram/sim/run.py
```

1024/2048 规格为可选候选，需要先通过 `tools/memory_compiler.py` 生成至
`build/memory/`，再运行 `python3 ip/sram/sim/run.py --words 512 1024 2048`。
服务地址通过 MEMORY_COMPILER_URL 或 --service 指定；规格在
[ip/sram/configs.json](../ip/sram/configs.json)，不保存内网地址。
生成摘要保留规格、版本和文件 SHA-256，省略服务端物理目录。

工具或输入变化后必须重建相关证据。第三方库、模型和物理视图遵循各自许可；
本工程不附带标准单元 PDK 的获取权限。发布前运行 `python3 tools/check_repository.py`。
