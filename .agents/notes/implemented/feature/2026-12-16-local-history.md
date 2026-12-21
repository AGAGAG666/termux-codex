# Agent Note: 切换账号后保留本机历史列表

Status: implemented

## Problem

同一台设备上，切换账号后，用户能凭会话 ID 恢复某些本地对话，却在列表里找不到它们。只改恢复列表还会让 Agents 的置顶、搜索和翻页结果与恢复入口不一致。

## Decision

[本地历史补丁](../../../../patches/local-history.patch)在列举会话时按数据来源决定是否限定当前账号。它保留原会话的所有者和恢复时的权限检查。[账号选择与额度查询](2026-12-18-account-usage.md)仍按各自的登录记录处理。

| 入口 | 筛选规则 |
| --- | --- |
| 本地 `/resume`、`codex resume` 和 Agents 中的恢复列表 | 本地来源放开 `current_account_only`。仅有一个本地来源时，默认显示所有目录并包含非交互会话。 |
| Agents 列表 | `BackendRegistry` 保留连接的 `ThreadParamsMode`。嵌入式来源的普通列表、置顶、搜索和归档分页沿用同一条本地规则。 |
| Cloud、远程工作区和 Fork | 保留 `current_account_only = true`。本机的目录筛选不改变远端请求的账号范围。 |

本地守护进程和远端服务器都可能使用 `Remote` 请求句柄。只看句柄类型会把两种来源混在一起。升级时要检查新建分页对象、刷新置顶和切入归档时是否仍传递原来源的筛选条件。

## Alternatives considered

- 直接执行 `codex resume <ID>` 能沿用原生恢复流程，但要求用户预先保存或查找 ID，无法浏览历史。
- 只放宽目录和会话类型筛选，改动集中在恢复列表。账号过滤仍会排除其他登录的本地记录，Agents 的独立查询也不会随之改变。

## Consequences

[切换账号](2026-12-17-account-switching.md)后可以继续从原生列表查找本地对话。同设备上使用同一份历史的登录也可能看到其他账号的会话标题。列表可见性不能证明恢复、访问远端或继续执行任务的权限。

列表也不负责清理磁盘记录。退出时生成空文件的原因见 [SessionEnd 的路径处理](../bug-fix/2026-12-17-empty-session-end.md)。

## 升级验证

在干净的目标版本源码根目录，按[构建流程](../process/2026-12-16-termux-upstream-build.md)和 [sync.py](../../../../.github/scripts/sync.py) 的 `patches` 顺序应用全部功能补丁，再应用独立汉化补丁。每份使用 `patch --batch --forward --fuzz=0 -p1`。补丁能应用只能证明上下文匹配，列表范围还要单独验证。

用两个测试登录分别创建本地会话，切换后对照恢复列表、Agents 置顶和归档翻页。另查 Fork 和 Cloud 请求中的 `current_account_only`。在 0.179.0 源码中，[本地历史补丁](../../../../patches/local-history.patch)给 Cloud 置顶分页测试增加了账号筛选断言。测试名为 `cloud_pins_keep_all_pages_without_a_local_source_query`。
