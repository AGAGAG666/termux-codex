# Agent Note: 提前生成下一句，等当前回合结束再让用户接受

Status: implemented

## Problem

等回答结束才请求预测，用户可能已经开始打字。提前生成又会遇到回答中断、用户改写草稿、旧请求晚到等情况。任何一种情况都不应让 Tab 意外发送消息。

## Decision

[输入预测补丁](../../../../patches/composer-predictions.patch)把生成、显示和接受分开。嵌入式服务只为当前活动会话发起 `thread/sample`。实时回答进入 `FinalAnswer` 时，只有在输入框为空且可直接输入、没有待发消息等条件满足时，才提前请求。若未提前发起，可在回合正常完成时请求。

- 同一回合最多发起一次。取消后保留回合 ID，避免完成通知再次触发。结果只匹配仍在等待的请求 ID，迟到的旧结果丢弃。
- 回合正常结束后才显示建议，末尾标注 `—— ↹ Tab`。输入文字会隐藏未接受的建议，删空草稿可以再看到它。接受时先清除建议再填入草稿，所以删掉已接受的文字不会再次显示它。
- 普通聊天输入框里，裸 Tab 只接受可见建议。已有文字时不发送、不排队、不打断当前任务。补全弹窗和历史搜索保留各自的按键处理。

## Alternatives considered

- 只在回合结束时采样可以拿到完整回答，但用户要等整个预测请求返回。
- 沿用 Tab 排队可以保留原有快捷键，但用户想接受预测时可能误发自己正在写的草稿。

## Consequences

提前请求能把部分等待时间移到回答期间，也可能依据尚未完成的回答生成建议。即使用户没有接受，采样仍可能消耗额度。`CODEX_TAB_PREDICTIONS=0` 可停用采样。

## 验证

在按[构建流程](../process/2026-12-16-termux-upstream-build.md)应用补丁后的 `codex-rs` 目录运行 `cargo test -p codex-tui tab_prediction` 和 `cargo test -p codex-tui early_prediction`。另用 `tab_never_queues_or_steers_a_nonempty_chat_draft` 检查非空草稿。分别测试“输入后删空”和“接受后删空”，两者应得到相反结果。
