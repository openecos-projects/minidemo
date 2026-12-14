# Git 开发流程

每个新 IP 从完成验收的分支建立增量分支。分支包含对应的 RTL、验证、固件、约束和文档，
后续分支继承这些内容。本地完成开发与验收后，按明确的同步请求推送。

## 日常开发

在选定的验收分支上执行：

```sh
git switch -c feat/next-ip
# 修改实现并执行对应验证
python3 tools/check_repository.py
git diff --check
git add <本次修改的文件>
git commit -m "feat(soc): integrate the verified peripheral"
```

生成文件放在 `build/` 或 `out/`，机器配置放在忽略的 `.local/`。
工具和工艺路径通过环境变量配置，不提交服务器地址、凭证或工具缓存。

## 提交规范

标题和正文使用英文 Conventional Commits：

```text
type(scope): describe the change

Explain the behavior, purpose and relevant validation.
```

`feat` 用于功能，`fix` 用于修复，`perf` 用于性能，`test` 用于验证，
`build` 用于工具和后端，`docs` 用于文档。范围使用 `core`、`soc`、IP 名称或 `backend`。
需要调用方调整接口时使用 `!` 和 `BREAKING CHANGE:`，明确新的接口要求。

一个 IP 分支通常包含以下提交，直接相关的测试随实现提交：

1. `build(i2c): import upstream RTL and reference dependencies`：第三方源码、模型、许可和来源。
2. `feat(i2c): add optimized controller and standalone verification`：独立实现、契约、验证和评估。
3. `feat(soc): integrate I2C and system regressions`：总线、IRQ、PAD、固件、约束和整机回归。

独立的性能优化、IO 配置和后端工作分别提交。实现和测试须在提交边界具备完整依赖。
文档说明当前接口、配置、使用方法、验证范围和后续工作。

## 分支维护与发布

IP 的修复提交到所属分支，再按依赖顺序传播到后续分支；传播后检查源文件、配置和验证输入。
独立 IP 验收通过后接入 SoC，流程见 [IP 开发流程](IP_WORKFLOW.md)。

发布前固定 RTL、固件、模型、约束、库和工具版本，从干净检出运行声明的验收。
报告必须绑定准确输入及产物摘要，失败或超时保持其实际状态。
完成审核后创建说明发布范围的标签，并按明确请求推送对应分支及标签。

```sh
git tag -a vX.Y.Z -m "Release scope and verification boundary"
git bundle create ../minidemo-backup.bundle --branches --tags
git bundle verify ../minidemo-backup.bundle
```

bundle 保存 Git 对象和引用；本地工具、机器配置及生成结果单独备份。
