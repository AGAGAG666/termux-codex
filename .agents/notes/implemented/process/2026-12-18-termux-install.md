# Agent Note: 用裸域名安装 Termux Codex 并验证动态库和启动结果

Status: implemented

## Problem

手机需要一条固定命令安装最新的 ARM64 包，同时浏览器访问主域名仍要进入博客。设备上的旧版 `openssl` 可能满足包名依赖，却没有 Codex 需要的 `libssl.so.4` 和 `libcrypto.so.4`。即使 SHA-256 校验通过、APT 显示已安装最新版，Android 链接器仍可能拒绝启动。

## Decision

在 ARM64 Termux 中运行 `curl -fsSL https://mcag.top | bash`。Cloudflare 代理主域名，仅当主机为 `mcag.top`、路径为 `/` 且 User-Agent 以 `curl/` 开头时，返回 302 跳转到本仓库 `main` 上的 [install.sh](../../../../install.sh)。浏览器访问首页仍由原站跳转到博客。

脚本先检查两份动态库。缺库时，交互式终端运行 `apt update` 和 `apt full-upgrade`，通过 `/dev/tty` 接收用户确认，避免从脚本管道读取回答。非交互环境停止并提示手动升级。升级后仍缺库且已安装的 `openssl` 文件清单包含 `libssl.so.4` 时，脚本重装一次该包。若仍缺库，停止下载并提示检查软件源。

脚本从 [构建与发布流程](2026-12-16-termux-upstream-build.md)生成的最新 Release 标签提取版本，按同一标签下载 `.deb` 和同名 `.sha256`。摘要匹配后交给 APT 安装，再运行 `"$PREFIX/bin/codex" --version`。即使 APT 没有更新任何包，也要验证启动结果。

## Alternatives considered

- 独立子域名 `codex.mcag.top` 可以保留主域名的原有代理设置，显式路径 `mcag.top/codex` 则不依赖客户端标识。两者都要在安装命令里多写一段地址，用户选择了裸域名。
- 只依赖 APT 解析包名能省去脚本里的升级分支，但当前包只声明依赖 `openssl`，无法据此判断设备是否提供所需的动态库。

## Consequences

脚本可以独立于安装包更新。Cloudflare 规则在仓库外维护，开启代理会影响主域名的全部流量。自定义 User-Agent 的 curl 可能拿到博客页面。缺库时的完整升级可能同时更新其他软件包，用户可以取消。若构建改用其他 OpenSSL 主版本，需要同步调整库名检查。

## 验证

在仓库根目录运行 `curl -fsSL https://mcag.top | cmp - install.sh`，退出码应为 0。用 `curl -sSI -A Mozilla/5.0 https://mcag.top/` 确认浏览器入口仍跳转到 `https://blog.mcag.top/`。

分别模拟缺少任一库、取消升级、软件源只有旧版和摘要不匹配。修复后应继续安装，其余失败场景应在安装 Codex 前退出。真机上用 `dpkg-query -W codex` 核对完整修订号，用 `codex --version` 检查能否启动。后者只显示上游版本号。
