# Agent Note: 用 /codex 安装 Termux Codex 并验证动态库和启动结果

Status: implemented

## Problem

手机需要一条固定命令安装最新的 ARM64 包，同时主域名首页始终进入博客。设备上的旧版 `openssl` 可能满足包名依赖，却没有 Codex 需要的 `libssl.so.4` 和 `libcrypto.so.4`。即使 SHA-256 校验通过、APT 显示已安装最新版，Android 链接器仍可能拒绝启动。

## Decision

在 ARM64 Termux 中运行 `curl -fsSL https://mcag.top/codex | bash`。Cloudflare 将 `/codex` 通过 302 跳转到本仓库 `main` 的 [install.sh](../../../../install.sh)。根路径 `/` 跳转到博客，不能把根路径的返回内容交给 Bash。

脚本先检查两份动态库。缺库时，交互式终端运行 `apt update` 和 `apt full-upgrade`，通过 `/dev/tty` 接收用户确认，避免从脚本管道读取回答。非交互环境停止并提示手动升级。升级后仍缺库且已安装的 `openssl` 文件清单包含 `libssl.so.4` 时，脚本重装一次该包。若仍缺库，停止下载并提示检查软件源。

脚本从 [构建与发布流程](2026-12-16-termux-upstream-build.md)生成的最新 Release 标签提取版本，按同一标签下载 `.deb` 和同名 `.sha256`。摘要匹配后交给 APT 安装，再运行 `"$PREFIX/bin/codex" --version`。即使 APT 没有更新任何包，也要验证启动结果。

## Alternatives considered

- 裸域名更短，但依赖 User-Agent 才能区分下载脚本和访问博客。独立子域名可以隔离两种入口，代价是多维护一条 DNS 记录。使用同一域名的不同路径，安装命令和博客各有固定入口。
- 只依赖 APT 解析包名能省去脚本里的升级分支，但当前包只声明依赖 `openssl`，无法据此判断设备是否提供所需的动态库。

## Consequences

脚本可以独立于安装包更新。Cloudflare 规则在仓库外维护，变更时需要同时核对 [README](../../../../README.md) 中的中英文命令和实际响应。缺库时的完整升级可能同时更新其他软件包，用户可以取消。若构建改用其他 OpenSSL 主版本，需要同步调整库名检查。

## 验证

在与线上 `main` 同步的仓库根目录运行 `curl -fsSL https://mcag.top/codex | cmp - install.sh`，退出码应为 0。用 `curl -sSI https://mcag.top/` 确认根路径跳转到 `https://blog.mcag.top/`。两项检查都不执行下载的脚本。

分别模拟缺少任一库、取消升级、软件源只有旧版和摘要不匹配。修复后应继续安装，其余失败场景应在安装 Codex 前退出。真机上用 `dpkg-query -W codex` 核对完整修订号，用 `codex --version` 检查能否启动。后者只显示上游版本号。
