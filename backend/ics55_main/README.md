# ICS55 main 开源后端评估

本目录适配 Yosys、OpenSTA 和 OpenROAD，使用固定 PDK main 快照
`daa0e7a246a81aac8c7cdc4eeb2bd4eacac7452e` 的 9TSVT 标准单元及 CDG IO。
它直接读取公开 PDK 文件；原厂文件保持不变，工具需要的转换及验证放在运行目录。
已记录的固定配置结果见 [评估报告](RESULTS.md)。

| 层级 | 本流程范围 |
|---|---|
| 内部 `rv32_soc` | 9T 综合、五角预布局 STA、布局、CTS、信号布线、独立路由检查和五角估算 RC 时序 |
| 带 IO `rv32_asic_top` | 19 个 CDG pad、32 个 SRAM 宏和 1 个 ROM 宏的映射与连接检查、五角预布局 STA、RTL 功能回归 |
| 验证 | Liberty 导出的门级模型＋原厂 SRAM/ROM 模型程序回归；布线网表逐单元功能与连接等价及负向控制 |

物理实现边界是内部 SoC，不包含完整 IO/PG/ESD 环；不做寄生参数提取。
布线后 STA 使用布线前保存的全局路由 RC 估算，不是详细金属几何提取结果。
独立 DRC 采用 OpenROAD 支持的 LEF 路由规则，不等同于 foundry DRC/LVS。

## 工具与配置

机器路径通过忽略的 `.local/pdk-main.env` 设置，再显式加载：

```sh
export ICS55_PDK_ROOT=/path/to/icsprout55-pdk
export YOSYS=/path/to/yosys
export OPENSTA=/path/to/sta
export OPENROAD=/path/to/openroad
export VERILATOR=/path/to/verilator
export CROSS_COMPILE=/path/to/riscv64-unknown-elf-
```

已使用 Yosys `0.68+132 (13b43f8c8-dirty)`、OpenSTA `2.0.17`、OpenROAD
`v2.0-17598-ga008522d8`。
门级仿真使用支持定时事件的 Verilator 和 C++20 编译器。
ROM 使用保留有效读事件延迟的仿真适配副本；原厂模型和副本均通过独立总线检查。
副本对原模型中的未知地址取消操作直接报错，不覆盖四态时序签核；详见 [Boot ROM](../../ip/bootrom/README.md)。
Verilator 为 `5.033 devel (v5.032-21-g87d856339)`；测试驱动显式设置
`VerilatedContext::threads(1)`，避免默认按整机硬件线程数创建线程池。

`limited.py` 使用 systemd 用户服务限制每次运行：32 GiB 内存、禁用 swap、8 核配额与亲和性、
128 个任务、最长两小时。按下面顺序串行运行，不并发启动多个重任务。
日志记录实际命令和 `/usr/bin/time -v` 资源信息。

## 运行

从仓库根目录执行，选择从未使用的新运行名称。每阶段保留输出目录，不覆盖旧报告。

```sh
set -e
. .local/pdk-main.env
run_name=example
run_dir="$PWD/build/runs/$run_name"
mkdir -p "$PWD/build/runs"
mkdir "$run_dir"
python3 backend/ics55_main/limited.py -- python3 sim/rv32/soc_synth.py \
  --out "$run_dir/synthesis" \
  --std-lib "$ICS55_PDK_ROOT/IP/STD_cell/ICsprout55_SC9T_BASIC_SVT/liberty/ICsprout55_9TSVT_tt_v1p2_25c_basic_nldm.lib" \
  --abc-driver BUFX2_9TSVT
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/run.py --run "$run_name" --stage chip
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/run.py --run "$run_name" --stage sta
python3 backend/ics55_main/constraint_audit.py --run "$run_name"
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/run.py --run "$run_name" --stage physical
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/run.py --run "$run_name" --stage post-route
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/verification.py --run "$run_name" --stage gate
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/verification.py --run "$run_name" --stage equivalence
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/parasitic_audit.py --run "$run_name"
python3 backend/ics55_main/summarize.py --run "$run_name" --require-clean
```

以上命令完成独立后端评估。以相同物理结果执行[主线验收](../../docs/MAINLINE_VALIDATION.md)
时，使用同一环境和运行名，主线各阶段目录须尚未创建。

```sh
for stage in functional backend audit; do
    python3 backend/ics55_main/limited.py -- python3 sim/rv32/mainline.py \
        --run "$run_name" --reuse-backend --stage "$stage" || exit 1
done
```

主线追加恢复场景对比、五角 SPI 生成时钟路径复核，以及两种 Flash 延迟下
RTL、原厂 SRAM 和综合门级模型的整机程序逐半拍端口对比。

综合和 STA 使用 SYS 100 MHz / SPI 50 MHz；SYS 与 SPI 保持相关时钟。
Flash/板级输入预算固定为 8.1 ns，GPIO 负载 0.5 pF，其余包外输出负载 5 pF。
五角为 TT/25°C、SS/125°C、SS/−40°C、FF/125°C、FF/−40°C，标准单元、SRAM、ROM 和 IO 对应匹配。
独立约束审计逐一核对未约束端点的常量连接、首级异步输入或 SPI 生成时钟身份。
预布局复审要求两个边界各五个唯一库角，按原始网表和约束重建输入并核对执行脚本、
库、命令、日志、最差余量和端点分类。预布局违例保留用于诊断，布线后单独验收。

OpenSTA 2.0.17 不接受结构网表内部 `wire signed` 声明。转换只去掉该声明修饰符，
并用 Yosys 分别重读前后网表，核对所有端口、单元连接、常量和网络别名位完全相同。
这是语法兼容转换，不改变位宽或逻辑。

## 物理配置与结果边界

内部 SoC 使用 1200×1200 µm 边界、`SC9T_site` 行和 0.35 初始目标密度。
32 个 SRAM 分七排交错放置，每排四个或五个。4 KiB ROM 位于阵列上方。
电气修复期间在密集行预留一个 TAPX1 位置，完成信号放置后允许插入物理单元。
缓冲器、时钟缓冲器和 tie cell 均选自 9TSVT。默认详细布线最多 20 轮。
五角库共同参与 setup/hold 和电气修复；超载时钟节点分成 fanout≤16 的非反相分支。
常规 resizer 无法处理的最大驱动逻辑输出使用非反相缓冲隔离负载。
仅接收端报告转换时间超限时，沿信号网回溯到唯一驱动端，并合并同一驱动端的请求。
全局布线的时序和电气检查须无违例才进入详细布线；所有插入单元须通过布线网表等价检查。
原技术 LEF 的未使用 `DefaultTaper` NDR 引用不存在的 `MET1_POLY`，仅在副本中移除该 NDR；
信号布线间距与 via enclosure 规则保持不变。MET1 引脚逃逸 via 依据原 `MET2_MET1` 规则生成。

线电阻来自技术 LEF；线电容使用 PDK `ICsprout55_TYP.captab` 的参考线宽与双侧邻线间距表，
按 `Cg + Cl + Cr` 折算为对地电容，记录每层的数值和单位。
布线后五个库角统一使用此典型 RC 估算，不能称为五种 RC 工艺角。这是典型参考线估算；
不包含实际相邻层几何、开关相关耦合或 OCV，不能外推为签核寄生上界。

所有原始时序、电气和 DRC 违例均保留。`RECORDED` 只表示取得确定报告，
`ROUTED_REQUIRES_INDEPENDENT_CHECK` 只表示布线流程完成，均不代表时序或 DRC 通过。
最终判断须结合独立 DRC、漏布线、所有时序余量、等价和功能验证。
100 MHz 为必须通过的五角目标；TT 125/150 MHz 另外记录作为频率探索。
流程输出位于 `build/runs/<run>/`，目录说明见[主线验收](../../docs/MAINLINE_VALIDATION.md#run-directory)。

详细路由显式限制为 MET1–T4M2。完成全局路由但在详细路由中止的运行，可以用
`route_checkpoint.py --parent <run> --run <new_run>` 重新布线其 `pre_detail.odb`。
详细布线开始前，流程将输入网表、ODB、五份估算 SPEF、RC 脚本、配置、执行脚本和规则报告
的摘要写入 `pre_detail.json`，并将其哈希写入日志和结果。恢复时逐项核对父运行及副本，
缺失原始摘要的运行须重新生成。入口同时核对原库、约束和工具。输出须重新执行
`post-route`、门级回归、等价、RC 覆盖和最终审计。父运行与失败记录保留。

汇总器核对输入、各阶段网表和报告哈希、等价负向控制及四态 IO 检查。
单元统计排除 Yosys 的 `$scopeinfo` 元数据；面积包括 32 个 SRAM 宏和 1 个 ROM 宏。
审计以文件内容为依据，Git 提交号仅标识来源。默认核对当前工作树；
`--source-tree <snapshot>` 可指定与运行记录逐项匹配的完整源码快照。
布线后复审按角核对实际 Tcl 的库组合、周期、ODB、SDC 和 SPEF，检查执行命令及日志摘要。
运行目录的 audit.json、initial_audit.json 和 documentation_audit.json 如存在，证据摘要必须一致。
用 `--previous-audit <file>` 可同时复核指定的上次审计。测试入口为 `python3 backend/ics55_main/acceptance_test.py`。
审计输出为独立 `audit.json`，或通过 `--out <file>` 指定新文件；已有文件不覆盖。
`--require-clean` 在实现检查未闭合时返回非零状态。输入不匹配始终拒绝验收。
负向检查入口为 `python3 backend/ics55_main/audit_test.py`。

独立重载发现路由器报告未包含的局部违例时，可以只拆除报告涉及的信号网络并重布。
下例针对 MET1 间距标记与 `PDK_VIA1_HV` 的下层矩形相接的情况。
`--avoid-marked-access` 在这些过孔中心添加临时 MET2 障碍，重布后移除，
检查放置并逐字节比对信号网表。无匹配点时该选项会报错。
其他几何违例可省略此选项运行普通重布。保留输入运行及其原始失败报告，
确认门级回归已经完成。物理数据库和后续检查写入新运行。
以下命令以原始运行名 `example` 为例。最后一步还需按[版图预筛](drc/README.md)
配置 KLayout 和 Z3。

```sh
set -e
. .local/pdk-main.env
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/repair_detail.py \
  --parent example --run example_repaired --avoid-marked-access
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/run.py --run example_repaired --stage post-route
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/verification.py --run example_repaired --stage equivalence
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/parasitic_audit.py --run example_repaired
for stage in functional backend audit; do
    python3 backend/ics55_main/limited.py -- python3 sim/rv32/mainline.py \
        --run example_checked --backend-run example_repaired --reuse-backend --stage "$stage" || exit 1
done
bash backend/ics55_main/drc/run.sh example_checked
```

修复不修改 RTL、单元连接、布局或规则。全局路由 RC 估算沿用同一逻辑与布局的输入运行；
局部详细几何变化没有寄生提取。必须重新检查独立 DRC、漏布线、时序、等价及 RC 覆盖。

对于定位到标准单元引脚内部的单个 MET1 间距标记，`pin_access.py` 可以在新运行中
移动一个明确指定的过孔。它只接受 R0 信号引脚、制造网格上的单轴小位移，且原位置和新位置
的 MET1 过孔矩形必须完整包含在同一引脚矩形中。参数坐标使用数据库单位：

```sh
python3 backend/ics55_main/limited.py -- python3 backend/ics55_main/pin_access.py \
  --parent example_repaired --run example_access \
  --net NET_NAME --instance INSTANCE_NAME --pin PIN_NAME --via VIA_NAME \
  --x X_DBU --y Y_DBU --dx DX_DBU --dy DY_DBU
```

该步骤核对 DEF 往返导入只改变选定过孔，拒绝超大位移、越出引脚和双轴移动，
并把所有祖先输入清单展开到当前清单。其输出仍须重新运行 `post-route`、`equivalence`、
`parasitic_audit.py` 和最终汇总。工具支持的零 DRC 不能替代工艺签核。

## 归档与版图预筛

从仓库根目录运行 `python3 backend/ics55_main/run_layout.py --run <run>`，
可为已有的分阶段归档建立相对链接。原始文件、命令和散列保留在原位。
同名链接指向不同结果时命令会停止。备份时需同时保留链接目标。

完成主线审计后，可用[预筛流程](drc/README.md)在同一运行下检查内部版图。
已有独立 ICS55 版图预筛结果时，也可将它关联到对应运行。
预筛目录应含 `inputs.sha256`、`summary.json`、`route/` 和 `metal/`。

```sh
python3 backend/ics55_main/run_layout.py --run "$run_name" --drc "$screen_dir"
```

其中 `screen_dir` 指向实际预筛目录。命令核对原布线检查点、配置、DEF、网表、
估算 SPEF 和候选 GDS 的摘要。通过后可从 `drc/summary.json` 查看预筛结论，
从 `drc/route/routed.odb` 查看重布线数据库，从 `gds/unfilled.gds` 和
`gds/rv32_soc.gds` 读取金属填充前后的版图。关联操作保留预筛的 OPEN 状态，
不触发新的硬件验收。
