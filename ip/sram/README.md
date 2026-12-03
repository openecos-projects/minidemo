# CX55 SRAM

初始高性能组织采用 `ics55_ecos_sram_512x32_m4_vt2_ports`：512×32 bit、mux4、
LVT、按位写、显式电源端口版图。16 个银行构成 32 KiB；程序/数据各一组共 64 KiB。
备用组织和生成参数在 `configs.json`。

选定宏的完整原厂产物保存在 `lib/sram/`，包括仿真模型、八角 Liberty、LEF、GDS、
SPICE、datasheet、电源与测试模型。相邻 manifest 固定请求参数、编译器运行环境、
规格来源和全部 SHA256；文件内容直接复制，不修改原厂模型。

`rtl/cx55_sram.sv` 提供32位请求/响应接口，将字节 strobe 展开成低有效 WEB。
写响应数据固定为零；错误访问不使能宏；背压时停止接受新请求并保持响应。
宏不复位，复位只清空接口状态。MARE=0 使用已表征默认读裕量，MAR 固定为 8。
功能仿真可用 `SIM_MODEL=1`；综合使用真实宏，不综合行为数组。
生产物理网表须按 LEF/Liberty 的 VDD/VSS 完成全局电源连接；RTL 默认省略
可选 `POWER_PIN`，与编译器原厂模型默认接口一致。

```sh
python3 ip/sram/sim/run.py
# 可选：配置 MEMORY_COMPILER_URL 后生成其他候选宏
python3 tools/memory_compiler.py
python3 ip/sram/eval/evaluate.py
```

四态回归同时实例化原厂模型和快速模型，以独立字节数组为期望值；比较全部地址、
16 种字节掩码、跨银行地址、随机等待/背压、非法地址/对齐及复位中断响应。
原厂模型保留真实延迟，当前功能对照使用 20 ns 时钟；高速可行性由 Liberty/STA
另行检查，不能把 Icarus 的功能通过当作时序签核。

评估综合完整 32 KiB 银行包装，原厂宏保留为真实 Liberty 时序单元。
通过每银行缓冲树处理 WEB 扇出和输入 hold，同时修复少量组合单元驱动能力。
脚本独立剥离新增 buffer，核对全部原引脚连线与端口；对 buffer/尺寸替换核对
Liberty 布尔函数。缓冲只在评估网表中，最终 SoC 仍须按实际路径重新修复。

当前 512-word 组织在 5 ns 周期、五个同时具备标准单元与 SRAM 库的 PVT 角，
最差 setup=0.9320 ns、hold=0.0456 ns（已扣 uncertainty），电气规则零违例。
固定 MARE/MAR 导致 80 个常量端点提示，必须审计为这 80 个特定引脚；
其他未约束端点不允许忽略。实际布线、时钟树和其他缺少匹配库的 PVT 尚未签核。
