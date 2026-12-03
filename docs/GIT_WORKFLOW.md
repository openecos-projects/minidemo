# Git 上传与版本维护

项目目录：`.`。

## 已保存的历史

开发历史从 `500b355`（开发基线）开始，到已验收 RTL 提交 `90bfeb3` 共 25 次提交，
覆盖 RV32 核、M/C 扩展、SRAM/SoC 接入、性能优化、差分/形式验证与交接资料。
这些是开发里程碑提交，并非每次临时编辑或每次求解器尝试的独立提交。
更早的原 minidemo 内容作为开发基线保存，不能据此认为其全部历史迭代也有独立提交。

本流程文档单独提交在验收版本之后，不改 RTL。主分支保留 `master`。
已验收 RTL 使用附注标签 `v0.1.0-rv32imc-dev`，固定指向 `90bfeb3`；
它表示开发验收版本，不表示物理流片签核。

```sh
cd .
git status --short --branch
git log --graph --oneline --decorate --all
git show --stat v0.1.0-rv32imc-dev
```

`build/`、各级 `out/`、`.baseline_snapshot/` 和 Python 缓存由 `.gitignore` 排除。
仿真二进制、波形、求解器模型/见证与完整验收报告不会随普通 Git push 上传；
源码、脚本、约束和文档会上传。`git archive` 生成的源码包不含 `.git` 历史。

仓库已跟踪 SRAM Liberty/LEF/GDS、IO 模型及原 IP 文件。上传目的地应为允许
存放这些工艺/IP 资料的内部或私有仓库；外部 CX55 标准单元库仍由本机授权路径提供。

## 首次上传

在代码托管平台创建空仓库，建议名称 `minidemo_dev`；不要自动生成 README、
LICENSE 或 `.gitignore`，这样可以直接保留本地现有提交链。复制该仓库的 SSH 地址。
以下地址是占位内容，执行前替换成真实地址。

```sh
cd .
git remote add origin '替换成你的Git仓库SSH地址'
git remote -v
git push -u origin master
git push origin tag v0.1.0-rv32imc-dev
git ls-remote --heads --tags origin
```

将远端默认分支设置为 `master`。推送主分支会包含它的全部祖先提交，保留上述
开发历史；标签需要单独推送。无需重新 `git init`，也无需重新提交全部源码。
如果远端已存在独立历史，先 `git fetch origin` 检查提交图，再决定如何合并。
已有 `origin` 时，先检查它；确认需要更换地址再使用 `git remote set-url origin ...`。

若团队统一要求 `main`，可在首次上传前执行 `git branch -m master main`，
并将本流程所有 `master` 替换为 `main`；分支改名不会改变提交内容和标签。
本次整理没有替你改名或设置远端。

## 日常开发

保持一个已验收主分支，每项核或 IP 改动开独立功能分支。例如：

```sh
git switch master
git pull --ff-only
git switch -c feat/next-core
```

修改后先运行与改动相关的测试；涉及发布验收时，按核 README/交接文档重建
受影响的仿真、形式与时序证据，再执行：

```sh
python3 sim/rv32/acceptance.py
git diff --check
git status --short
git diff
git add -p
git diff --cached
git commit -m 'core: describe the change and its purpose'
git push -u origin feat/next-core
```

`git add -p` 只暂存已跟踪文件中的选定改动；新文件需按实际路径执行
`git add path/to/new_file`。提交前核对暂存内容，确保新 RTL、测试与必要 filelist
一起提交。统一验收会核对当前输入摘要，旧报告不能替代修改后的验证。

在托管平台创建合并请求，目标为 `master`，记录改动、验证入口、结果及限制。
需要保留逐次开发提交时采用普通 merge；发布分支和已发布标签保持稳定。
合并后在本地 `git switch master`、`git pull --ff-only` 更新。

## 发布版本

对准备发布的确切提交完成严格验收并保存报告，工作区干净后再创建附注标签。
例如下一版本为 `v0.2.0-rv32imc-dev`，命令如下；版本号按实际里程碑调整。

```sh
git status --short
git rev-parse HEAD
git tag -a v0.2.0-rv32imc-dev -m 'RV32IMC development acceptance; see matching reports'
git push origin master
git push origin tag v0.2.0-rv32imc-dev
```

将对应 `build/rv32_core/acceptance.json`、源/证据摘要、工具版本和交接资料
保存为该版本的内部 Release 附件或制品。需要保留形式证明原始证据时，还要保存
报告引用的模型、配置、日志和见证；仅复制顶层 JSON 不能还原完整证明产物。
现有 `build/rv32_release/90bfeb3/` 含源码快照、37 份顶层报告快照及清单，
完整模型和见证仍在对应 build 路径下。

## 克隆与离线备份

其他机器从远端克隆可获得代码和 Git 历史：

```sh
git clone '替换成你的Git仓库SSH地址' minidemo_dev
cd minidemo_dev
git log --oneline --decorate -10
git switch -c reproduce/v0.1.0 v0.1.0-rv32imc-dev
```

编译工具、工艺库和 build 产物需要按 [开发交接](RV32_HANDOFF.md) 准备；
克隆并不复制被忽略的环境与验证产物。

本次完整提交与标签备份位于
`build/git_backup/minidemo_dev-20261203.bundle`，相邻 `SHA256SUMS` 固定文件摘要。
bundle 保存已提交历史及 Git 引用，不包含未提交文件、被忽略产物或远端凭据。
可将 bundle 复制到另一机器后恢复：

```sh
git clone minidemo_dev-20261203.bundle minidemo_dev-restored
cd minidemo_dev-restored
git log --oneline --decorate -10
git remote set-url origin '替换成你的Git仓库SSH地址'
```

后续制作新备份可运行 `git bundle create <新的备份文件名> --all`，并用
`git bundle verify <备份文件名>` 检查。波形、证明见证及未提交改动另行备份。
