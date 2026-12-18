# Agent Note: SessionEnd 只传递已经存在的会话文件

Status: implemented

## Problem

没有发送过消息的终端也会退出。若退出钩子为了取得路径而创建仅含元数据的会话文件，扫描磁盘的工具仍能列出这些记录，即使原生列表隐藏了它们。

## Decision

[退出钩子补丁](../../../../patches/empty-session-end.patch)只改变 `run_session_end_hooks` 获取路径的方式。先调用 `flush_rollout` 写出待保存内容，再用 `current_rollout_path` 和 `existing_rollout_path` 检查实际文件。已有文件才传路径，找不到时传空值，仍执行已配置的 `SessionEnd` 钩子。

顺序很重要。先查文件可能漏掉尚未刷盘的真实消息，调用通用的 `hook_transcript_path` 又会主动创建文件。刷新失败会记录警告，路径存在也不能证明最后一条消息已写入成功。

## Alternatives considered

- 继续使用通用路径函数，钩子可以拿到可读文件，但仅为退出提供路径就会创建记录。
- 只在[本地历史列表](../feature/2026-12-16-local-history.md)过滤空记录，能保持界面整洁，无法阻止磁盘文件累积或外部工具列出它们。

## Consequences

钩子需要接受空路径。此修复不删除旧记录，也不拦截其他读取或持久化路径。仅凭标题是 `home`、`Untitled task` 或预览为空，无法判断文件是否可以删除。

## 验证

在 `app-server/tests/suite/v2/session_end.rs` 中，EOF 和 SIGTERM 两种退出场景各启动两个空线程。核对两个钩子都收到通知、路径为空且对应文件不存在。归档和删除用例另用有消息的线程，检查钩子在文件被移动或删除之前能读取已写入的内容。
