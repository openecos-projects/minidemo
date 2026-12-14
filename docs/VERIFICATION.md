# 验证方法与范围

验收由独立 IP、处理器、系统程序和实现流程四层组成。结论必须与源、模型、工具、
约束和产物摘要匹配；失败、超时和未覆盖项目按实际状态记录。

| 层级 | 方法与边界 |
|---|---|
| IP | 定向边界、随机计分板、复位、并发竞争、负向控制及映射等价 |
| 指令行为 | Spike 差分、ACT4/Sail 配置内用例、RTL 和映射模型 |
| 基础 RVFI | 固定深度有界检查；不等同于无界证明 |
| M 扩展 | Booth/SRT 算术引理与实际核退休语义的组合证明 |
| CSR/机器控制 | 实际核归纳检查、断言覆盖和负向控制 |
| 启动 | ROM 总线、镜像 CRC/边界、UART 恢复与随机 SRAM 初态 |
| 系统 | ROM/Flash 启动、SRAM 访问、乘除、中断、外设及 UART 退出 |
| 实现 | 匹配库的 STA、连接检查、网表等价和声明范围内的物理规则 |

## 功能入口

```sh
make rv32-test rv32-lint rv32-vendor-test
make rv32-chip-test
make -C ip/i2c acceptance
make -C ip/plic acceptance
make -C ip/gpio acceptance
make -C ip/timer acceptance
make -C ip/pwm acceptance
make -C ip/wdg acceptance
```

独立模块契约见各 IP README，处理器证明范围见 [形式验证](../ip/rv32_core/formal/README.md)
和 [RVFI](../ip/rv32_core/rvfi/README.md)。独立计分板按接口观察建立期望值，错误注入须被检测。
系统 MMIO 测试检查地址、宽度、响应背压及命令只执行一次，程序回归检查引脚和软件可见结果。

## 时序与物理验证

使用 [当前实现入口](../backend/ics55_main/README.md) 的工具、库、SDC 和运行顺序。

门级功能模型不等于 SDF 时序仿真；标准单元、SRAM 和 IO 各自声明模型精度。
预布局 STA 不替代实际 CTS、布线寄生和 OCV。路由 DRC 只覆盖工具及规则输入支持的范围，
完整 IO/PG、foundry DRC/LVS、CDC/RDC、DFT/MBIST 和 IR/EM 按流片要求分别验收。

## 证据管理

运行目录独立命名，保存命令、输入摘要、工具版本、日志和结果。输入变化后重新建立相关证据，
不覆盖运行记录，也不凭文档或单个 PASS 字样宣布完整验收。官方选集通过不等于官方认证。
