# Git 维护

使用 master 维护开发主线，以标签保存版本。早期 old_ip 工程为 v0.0.0-oldip，
不维护平行发布目录。版本定位见 [版本说明](VERSIONS.md)。

## 日常开发

```sh
git switch master
git pull --ff-only
git switch -c feat/next-core
# 修改并执行对应回归
python3 tools/check_repository.py
git diff --check
git add <本次修改的文件>
git commit -m "Describe the change and its purpose"
# 本地验收后保留分支；需要同步时再逐个推送
# git push -u origin feat/next-core
```

把功能、验证和必要文档一起提交。不提交 build、out、.local、波形、工具缓存、凭证
或机器路径。原厂模型保留来源和 SHA-256；修改实现放在独立 IP 源中。审查回归后合入主线。

## 发布

1. 固定 RTL、固件、约束、模型、工具版本及测试输入。
2. 从干净检出执行声明的回归和严格验收，保留源与产物摘要。
3. 更新验证与交接文档；没有重跑的检查不能写成当前版本通过。
4. 创建带说明的标签并推送对应提交和该标签。

```sh
git tag -a vX.Y.Z -m "Release scope and verification boundary"
git push origin master
git push origin vX.Y.Z
```

## 历史整理后的同步

此次整理改变了提交 ID。维护者核对新历史和备份后，再统一替换远端主线及受影响标签；
使用明确旧远端 ID 的 --force-with-lease，避免覆盖协作者的新提交。不要把旧主线 merge 回来。
协作者先保存未提交修改与个人分支，然后重新 clone；需要保留个人提交时，按
[历史映射](history-map.json) cherry-pick 到新主线并重新回归。
旧 clone、备份 bundle 和工作树不会因远端整理自动改变。

## 本地备份

```sh
git bundle create ../minidemo-backup.bundle master --tags
git bundle verify ../minidemo-backup.bundle
```

bundle 保存 Git 对象与引用，不包括忽略的工具、机器配置和验证产物；后者按需单独备份。

## 每个 IP 一条本地分支

新 IP 从最近验收分支建立下一条分支，形成顺序开发历史；每条分支提交 RTL、固件、
验证、约束与文档。当前顺序为 `feat/i2c-integration` → `feat/plic-integration` →
`feat/gpio-integration` → `feat/timer-integration` → `feat/pwm-integration` → `feat/wdg-integration` → 后续新增 IP 各自建立新分支。本地维护，不自动推送。按相同顺序推送、审阅和合并，
后续分支自然包含前一 IP 的已验收提交。

独立优化先于 SoC 接入，具体验收顺序见 [IP 开发流程](IP_WORKFLOW.md)。

已有 IP 的 RTL、约束和库配置修复直接提交到所属 IP 分支，再同步到所有后续依赖分支；
不另建长期修复分支。本地尚未推送的增量分支按依赖顺序重放提交，使修复成为共同祖先。
整理前保留 Git bundle，整理后校验设计快照、配置继承和有效验收证据。
