# 核内形式检查

所有任务使用实际 RTL。协议任务不替换乘法结果或 SRT 数据通路，
也不假设操作数在请求接受后保持不变。使用本机 OSS CAD Suite 的 Yosys、
SBY、ABC、Bitwuzla 和 BTORMC；产物只写入项目 `build/rv32_core`。

## 已证明的范围

| 任务 | 范围 | 方法 |
|---|---|---|
| add32 / add36 / add64 | 全输入加法等价 | 组合数学证明 |
| srt_step | 归一化除数下的商位范围、递推等式与余数范围保持 | Z3 |
| fetch protocol | 请求/响应、背压、重定向与复位协议 | 无界 PDR |
| fetch sequence | 指令顺序和数据 | 12 步有界检查 |
| counter | 4/8/16 位分段下完整 64 位计数、使能和半字写入 | 无界 k-induction |
| csr_equiv | 完整 CSR 架构状态及输出对固定参考逐周期等价 | 无界 k-induction |
| fetch_order | PC 顺序、任意逐次响应数据/错误、背压、重定向与复位 | 无界 k-induction |
| muldiv_protocol / mul_prove | 乘法恰好 4 个时钟沿后 ready，复位及背压保持 | 无界 PDR |
| muldiv_protocol / div_prove | 除零 1 沿、绝对值较小的被除数 4 沿、其余 22 沿；复位、背压及除零结果 | k-induction |
| div_deadline / prove | 除法最迟 22 个时钟沿后 ready；除零 1 个沿及对应结果；复位及背压保持 | 无界 PDR |

延迟包含接受请求的时钟沿。协议定义为 idle 时接受 start，结果 ready 后等待
consume；busy 时的 start 被忽略，consume 可以任意出现。初始周期必须复位，
其后复位完全自由；复位可以中止事务，故响应期限不要求跨越复位继续成立。
证明覆盖连续任意多次事务与任意长输出背压，无需公平性或输出必须被消费的假设。

除法精确分类延迟通过六步 k-induction：基例和归纳步均通过，结论不限于六个周期。
辅助性质描述状态机、倒计数、绝对值转换与操作数的关系，它们和目标性质一起证明；
没有把这些性质作为环境假设。独立 `div_deadline` 允许非零除法在期限之前返回，
用另一套 scoreboard 和 PDR 验证最大响应期限。

上述协议证明不证明任意一般输入的完整乘积/商/余数等价；除零结果是单独明确
验证的性质。一般结果仍由专项 RTL/网表整数模型回归、Spike 和 ACT4 检查，
SRT 单步证明也不能直接替代整个多周期除法器的结果证明。

`fetch_order` 以独立四项环形队列记录每次响应的数据和错误，不根据 PC 构造
固定数据；同一地址再次返回不同内容也在证明范围内。仅假设初始复位和响应必须
对应一笔已接受的请求，没有等待时限或消费公平性假设。实际 RTL 只增加只读观察端口，
删除这些声明和连接后必须逐字节恢复原源文件。参考队列与内部状态的辅助关系均为
待证断言。三个独热读写指针位置归一化为逻辑队列顺序，独热及指针/占用关系也必须证明。
六步基例和归纳步均通过，所以结论不限于六周期。
五份原始 BTOR 覆盖见证回放检查满队列、重定向恢复、背压请求作废、同时收发及错误响应。
负向检查只在 build 副本中故意接收已作废响应，必须找到并回放可达反例。

`counter` 用独立 64 位自增/写入模型核对分段实现，覆盖任意 increment、半字写入、
写数据和后续复位。显式写入抑制整次自增，另一半保持原值；各分段的进位关系作为
辅助断言一起证明。4/8/16 位配置各有五个可达覆盖，包含完整回卷、进位边界的
高/低半字写、禁止计数及非零复位；关闭高段进位的副本必须产生可回放的反例。

`csr_equiv` 保存固定的参考 CSR 实现，观察实际和参考的全部 324 位架构状态、
CSR 读数据、非法访问、IRQ、异常向量和返回 PC。除初始复位外不约束输入；
包括退休与写入同拍、trap/return 同拍以及三种中断同时有效。
观测端口可逐字节移除以恢复原 RTL；不替换计数或 CSR 逻辑。五份覆盖与
故意忽略 minstret 禁止位的反例均在原始 BTOR 模型重放。
参考等价不构成独立的完整机器特权级认证，也不代替 RVFI CSR 接口。

## 复现与证据

从项目根目录执行：

```sh
python3 ip/rv32_core/formal/datapath.py
python3 ip/rv32_core/formal/datapath_audit.py
python3 ip/rv32_core/formal/protocol.py
python3 ip/rv32_core/formal/deadline.py
python3 ip/rv32_core/formal/audit.py
python3 ip/rv32_core/formal/fetch_order.py
make -C ip/rv32_core fetch-gate-test
python3 ip/rv32_core/formal/fetch_audit.py
make -C ip/rv32_core csr-gate-test csr-formal csr-audit
```

任一任务非 PASS 时运行器退出非零。`audit.py` 默认同样拒绝未完成项；
`--allow-incomplete` 只用于导出明确列出待完成项目的部分报告，不改变证明条件。
算术协议的三个无界证明和三个 cover 任务全部通过。输出为
`build/rv32_core/arithmetic_protocol_acceptance.json`。
取指独立报告在 `build/rv32_core/formal_fetch_order/results.json`，记录源、配置、
实际模型和覆盖/反例见证摘要；任一正向任务失败或负向任务未捕获错误均退出非零。
`fetch_audit.py` 再次核对实际求解器副本、模型和原始见证，并审计同一输入下
RTL/映射网表的 160 万周期测试结果；汇总为 `build/rv32_core/fetch_acceptance.json`。

数学验收汇总在 `build/rv32_core/datapath_acceptance.json`。三个加法任务没有输入
假设，分别证明完整 32/36/64 位加法与进位。SRT 单步保留两个明确假设：除数已
归一化且当前余数满足范围；检查商位范围、五种递推结果及下一余数范围，共八项断言。
五份覆盖要求商位 -2/-1/0/1/2 均可达。故意断开 32 位加法器低段进位的副本必须
产生可回放反例。审计核对实际模型的断言/假设数量、源文件副本及全部证据摘要。
这些组合数学证明不包含整个多周期乘法器或除法器的一般结果证明。

CSR 汇总在 `build/rv32_core/csr_acceptance.json`：四项无界证明、20 份覆盖、两个
可达错误对照和 RTL/映射网表各 253,641 周期的独立计分板均验收通过。

审计核对源文件、SBY 配置、实际送入求解器的 RTL 副本，以及证明模型的 SHA256。
除法辅助观察信号接入前后，逐项核对原有单元类型、参数和连接，确认只有六个原本
未驱动的观察线成为内部信号的别名，没有切断数据通路或合并原有功能信号。
全部 26 项断言与唯一的初始复位假设保持不变。
审计回放三个 cover 任务的 11 份原始 BTOR 见证，分别覆盖完成、连续事务和复位中止后
恢复；另对满长度非零除法、除零和短路径构造自由输入序列并回放，确认实际触及
22、1、4 沿响应。构造只赋值模型的原有自由输入，不覆写内部状态转移。
将这些序列中的 start 全部清零必须使覆盖回放失败，防止错误地接收无请求的完成。

完整 CPU 的 RVFI 指令/一致性检查独立位于 `../rvfi/`。这里的单元级证明不消除
RVFI 的超时项目，也不构成全核或完整机器特权级的形式认证。
