# Agent Note: Termux 按源码内容复用 Rust 编译产物

Status: implemented

## Problem

只改一句 Android 语音提示，也要等整个 Rust 工作区重新编译。原有的 V8 静态库和 Cargo 下载缓存省去了部分准备时间，但没有保留 Rust 编译结果。直接搬回旧的 `target` 也有问题。重新解包和打补丁会改变文件时间，既可能触发无谓重编，也可能让带旧时间戳的改动漏编。

## Decision

[工作流](../../../../.github/workflows/termux.yml)先按 Termux 配方提交、Codex 源码包摘要和处理后的配方目录摘要查找 Rust 缓存。补丁变化时，允许退到相同配方提交和源码包下的缓存，让 Cargo 判断哪些依赖需要重编。[构建脚本](../../../../.github/scripts/sync.py)再按 Rust、C 编译器版本和 OpenSSL、libopus 库文件摘要隔离 `CARGO_TARGET_DIR`，打包也从该目录取程序。

打完补丁后，`source-times` 把每个常规文件的相对路径、SHA-256 和修改时间记入目标目录的 `termux-sources.json`。只有同一路径的内容与上次相同才恢复原时间。新增、修改或回退到更早内容的文件都使用新时间，让 Cargo 看到这次变化。

只有双语包通过校验、主键未精确命中且不处于 `voice` 测试时才保存编译结果。这样英文回退包和带测试文案的语音程序都不会写入下一轮的 Rust 缓存。

## Alternatives considered

继续只缓存 V8 和依赖下载，维护成本低，但每次小改动仍要重编 Rust 依赖。只接受完整缓存键命中，容易确认输入一致，却会在任何功能补丁变化时失去复用机会。

## Consequences

[常规构建](2026-12-16-termux-upstream-build.md)可以复用未变的编译结果，代价是传输缓存和逐文件计算摘要。换源码包或配方提交需要重新积累缓存。工具链或相关动态库变化时，即使 Actions 恢复了缓存，容器也会选用另一个目标目录。

## Verification

在仓库根目录运行 `python3 -B -m unittest discover -s tests -p test_contracts.py -k test_source_times -k test_prepare -k test_plan`，覆盖文件改动与回退、编译和打包目录、测速模式不发布。手动复测时先选 `cold`，再选 `voice`。两者固定使用版本记录中的上游和配方。`cold` 只跳过 Rust 目标目录的恢复，仍可复用 V8 和下载缓存。`voice` 要求命中缓存，并在打包后的语音程序中检查测试文案，防止旧二进制被误当成提速成果。

提交 `823c428` 的三次运行均跳过发布。下表按 Actions 的 `build` 作业起止计时，排除排队，包含准备、编译和包校验。每种情况仅测一次，不能据此推算上游升级或主程序改动的耗时。

| 构建 | Rust 输入新增或变化数 | build 用时 |
| --- | ---: | ---: |
| [#35 冷构建](https://github.com/AGAGAG666/termux-codex/actions/runs/50751005823) | 25,992 | 51 分 26 秒 |
| [#36 只改语音提示](https://github.com/AGAGAG666/termux-codex/actions/runs/50751064120) | 1 | 12 分 01 秒 |
| [#37 同版重建，生成 0.179.0-0.localhistory17 安装包](https://github.com/AGAGAG666/termux-codex/actions/runs/50761089079) | 0 | 9 分 33 秒 |
