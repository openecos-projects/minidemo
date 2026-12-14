# RV32 SoC 验证

```sh
make rv32-build-test
make rv32-test rv32-lint rv32-vendor-test rv32-chip-test
python3 sim/asic/cdg_check.py
python3 sim/asic/fixed_output_check.py
```

RTL、原厂 SRAM 和芯片仿真器通过 `build.py` 核对递归 filelist、引用头文件、
模型、构建文件、命令参数及工具可执行文件摘要。匹配时复用二进制；不匹配时在新目录
完整编译，编译成功且输入未变化后才更新二进制及其 `.manifest.json`。
Verilator 子 Make 显式使用清单中的 CXX 和 LINK。命令行 -MAKEFLAGS 优先，其次是环境变量，
默认用 g++ 编译并用同一驱动链接。失败构建会撤销清单，频率回归拒绝未绑定当前输入的仿真器。
`rv32-build-test` 检查依赖、参数、工具、产物篡改、新增引用和失败后恢复。
清单记录本机工具路径，因此应在目标机器重建，不能复制二进制后沿用验收。

系统检查 Flash 启动、SRAM、RV32IMC、中断、I²C、GPIO、Timer、PWM、WDG、软件复位和 UART 收发/退出。
芯片信号顶层包含 19 个 CDG pad；功能适配器与原厂开关级模型分别运行数字检查。
基础 SYS 100 MHz、SPI 50 MHz、UART 除数 54；模型不回标标准单元和 IO 的 SDF 延迟。
处理器证明见 [核说明](../../ip/rv32_core/README.md)，各 IP 的独立验证见其模块文档。
9T/CDG 门级、STA 和物理流程为后续开发项，配置见 [工艺说明](../../docs/PDK.md)。
