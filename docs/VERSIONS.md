# 版本与开发主线

工程按一条提交历史维护：原始简单核与 old_ip 外设是第一个版本，随后保存外设、
IO 和 RV32 处理器的开发提交。当前树不再包含 old_release 副本。用于回归的原 IP
仍在 rtl/vendor 等来源目录保留。

| 版本/阶段 | 内容 |
|---|---|
| v0.0.0-oldip | 简单核 + 原 old_ip UART/SPI，hello 与串口控制台 |
| RV32 开发基线 | 优化外设、IO 集成及新处理器接口契约 |
| RV32I → RV32IMC | SRAM、流水线、压缩指令、乘除、异常/中断和差分验证 |
| v0.1.0-rv32imc-dev | M 扩展、CSR 退休及机器控制证明闭合的开发验收版本 |
| 主线最新提交 | 可迁移工具配置、统一版本组织和文档维护 |

早期外设优化没有完整逐次提交记录，因此以实际保存的快照作为起点；不补造中间记录。
已有 RV32 开发提交保留顺序、作者和说明。

## 获取首个版本

```sh
git worktree add ../minidemo-v0.0.0 v0.0.0-oldip
cd ../minidemo-v0.0.0
make test console-test lint CROSS_COMPILE=riscv64-unknown-elf-
```

旧版本也是仓库根目录的完整工程，无需进入发布子目录。依赖见该版本 README。

## 历史标识与证据

为将早期快照接为首个祖先并清理历史服务器路径，提交 ID 已更新。
原提交到新提交的映射见 [history-map.json](history-map.json)。旧验证材料中的短哈希
是整理前标识，可据此定位。历史验收绑定当时脚本、RTL、模型与工具摘要。
路径整理改变脚本字节，即使 RTL 不变，也不能把旧 PASS 摘要当成当前脚本的完整验收。
本次复测范围见 [验证说明](VERIFICATION.md)，协作同步见 [Git 维护](GIT_WORKFLOW.md)。
