# 环境配置

命令从仓库根目录执行。脚本通过自身位置解析工程路径，不要求特定用户名或挂载点。

## 基础仿真

需要 Python 3、GNU Make、C++17 编译器、Verilator、Icarus Verilog，以及支持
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
| CX55_STD_LIB_DIR | CX55 标准单元多角 Liberty 目录 |
| CX55_IO_LIB_DIR | N55 IO 多角 Liberty 目录 |
| CX55_STD_LIB、CX55_IO_LIB | 单角默认 Liberty 文件覆盖 |
| OPENROAD | OpenROAD 可执行文件，用于物理试跑 |
| CX55_TECH_LEF、CX55_STD_LEF | 匹配金属栈的 CX55 工艺/标准单元 LEF |
| CX55_CAP_TABLE | CX55 典型角 captbl，用于初步布线 RC 估计 |
| MEMORY_COMPILER_URL | SRAM 编译服务地址 |

## 综合、STA 与形式验证

```sh
python3 tools/check_environment.py --backend
python3 tools/check_environment.py --formal
```

从授权来源安装 CX55 库。未配置时，库默认位于 `.local/pdk/cx55/std/lib` 和
`.local/pdk/cx55/io`。标准单元/SRAM 多角评估需要完整匹配角。旧 N55 IO 验收仅选择 TT，见
[IO 角配置](../backend/rv32/io_corners.json)；使用修正 OE 时序的 icsIOA_N55_3P3 TT 库。
IO 库名、角与假设见 [后端说明](../backend/rv32/README.md)。

形式验证使用相互兼容的 Yosys、SBY、求解器和见证回放工具。
OSS_CAD_SUITE_BIN 未设置时从 PATH 中的 sby 定位整套工具。
固定参考模型及架构测试安装入口见 [核说明](../ip/rv32_core/README.md)、
[RVFI 说明](../ip/rv32_core/rvfi/README.md) 与 `tools/bootstrap_*.py`。
首次下载需要网络；缓存位于被忽略的 build 目录。

当前 RV32 IO 改用 PDK main 的 CDG。旧工作流库路径不用于 ECC；ECC 项目显式绑定
PDK main 的 SHA 和 IO/SRAM 视图。数字 IO 迁移验收见 [IO 说明](../lib/README.md)。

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
