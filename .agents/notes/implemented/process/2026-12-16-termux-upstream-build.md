# Agent Note: 分开跟踪 Codex 正式版和 Termux 配方，验证后发布 ARM64 包

Status: implemented

## Problem

OpenAI 发布正式版和 Termux 更新 Android 构建配方的时间可能不同。即使两边都没更新，本地功能补丁也会改变安装包。只比较版本号会漏掉需要重建的改动。

## Decision

[同步脚本](../../../../.github/scripts/sync.py)选择 Codex 正式版、Termux 的 `packages/codex` 对应提交和本地补丁合并后的 SHA-256。[工作流](../../../../.github/workflows/termux.yml)每六小时检查一次，定时运行时三者均未变才跳过。配方落后时沿用其 Android 构建步骤并替换源码版本与摘要，配方领先或同版摘要不符时停止。

补丁按[本地历史](../feature/2026-12-16-local-history.md)、[输入预测](../feature/2026-12-17-tab-prediction.md)、[空会话退出](../bug-fix/2026-12-17-empty-session-end.md)、[账号管理](../feature/2026-12-17-account-switching.md)的顺序应用。构建使用正式版源码包，仓库内的源码快照不能替代目标版本的补丁验证。

## 缓存和发布

V8 的缓存键包含锁文件中的 V8 条目、Termux 配方目录和构建属性。容器先验证 Cargo 挂载目录可写，静态库与 Rust 绑定文件均非空才复用。Cargo 按锁文件摘要缓存依赖下载，允许恢复旧下载缓存，不缓存完整的 Rust 编译目录。

构建检查包名、版本、架构、两个可执行文件的 ARM64 标识及 Android 链接器。发布任务重新计算安装包摘要并核对远端 `main`。仅当分支仍指向本次构建提交时才写入 [upstream.json](../../../../upstream.json)，推送记录后再创建 Release。

## Alternatives considered

- 等 Termux 配方追上正式版再构建，能直接用同版校验值，但新版本的可用时间取决于配方更新进度。
- 手工委托独立构建可以处理单次适配，却要逐次交接补丁、取回产物并核对版本，难以持续跟踪三个输入。

## Consequences

把任一功能补丁的改动推到 `main` 也会触发构建。新上游可能使旧补丁失效，缓存命中也无法证明兼容。版本记录推送和 Release 创建分两步执行，若发布中断，应分别核对记录与公开附件。

## 验证

先在目标版本按同一顺序用 `patch --batch --forward --fuzz=0 -p1` 试套。出现 `.rej` 时按失败文件定位补丁，即使步骤名包含 V8，也要先排除补丁冲突。发布后核对 Release 中的安装包及同名 `.sha256`。架构和摘要检查不能替代真机启动测试。
