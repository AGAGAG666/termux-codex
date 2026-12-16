# Codex 0.178.0 for Termux · Android ARM64

这里提供原生构建配方和验收步骤。目标包是 `codex_0.178.0_aarch64.deb`，包含同版本的 `codex` 和 `codex-code-mode-host`。编译尚未通过完整验收。

## 交给 Dot 的任务

请在有足够磁盘的 Linux x86_64 构建环境中按下面的步骤编译，返回可下载的 deb、SHA-256 和验证结果。若受阻，报告首个失败命令和脱敏错误。保留签名和哈希校验，不要替换成 Linux musl 二进制，不要发布或推送。

## 构建

使用独立的构建机和 [Termux 官方构建工具](https://github.com/termux/termux-packages)。建议预留 50 GiB 可用空间和 16 GiB 内存，实际最低需求未测定。需要联网获取 NDK、Rust、Cargo、V8 及其子模块。小容量环境请先确认可用空间。Docker 路径需要可运行官方构建容器的主机。

在本仓库根目录用 Bash 执行以下命令，使用新的工作目录。补丁只升级包版本和源码校验值，删除旧包的 revision。其余 Android 适配沿用固定提交。

```bash
set -euo pipefail
rev=7cee0fbc1a64329584f4c22af6c399b66c1a2897
git clone --no-checkout --filter=blob:none https://github.com/termux/termux-packages.git termux-packages
git -C termux-packages checkout --detach "$rev"
test "$(git -C termux-packages rev-parse HEAD)" = "$rev"
patch -d termux-packages -p1 -F0 < version.patch
cd termux-packages
bash -n packages/codex/build.sh
(cd packages/codex && find . -type f | LC_ALL=C sort | xargs sha256sum | sha256sum | grep -F f285279e84c30535a31b35bda98132a4438d2ed8ab9b8c5fef7a914a647bd06a)
CONTAINER_NAME=termux-codex-178 ./scripts/run-docker.sh ./build-package.sh -a aarch64 -I -j 2 codex
```

若已在配好依赖的 Termux 构建环境内，最后一行直接运行 `./build-package.sh -a aarch64 -I -j 2 codex`。配方使用 [OpenAI rust-v0.178.0](https://github.com/openai/codex/releases/tag/rust-v0.178.0)，需要从源码编译 rusty_v8 152.2.0。不要直接替换成不同版本的预编译库。

## 交接要点

- 使用空的 Termux 构建环境，检查可用磁盘、NDK r30、Rust Android 目标、Clang 21、GN、Ninja 和 fuse-overlayfs。优先使用官方容器。直接在受限环境内运行时，先确认支持配方的文件系统挂载。
- 已核验上游源码 SHA-256 和版本补丁。上述目录摘要覆盖升级后的 13 个配方文件。三个 Codex 源码补丁和六个 V8 补丁已在云端应用成功。Android 工具链试编通过，不能据此判定 Codex 已编译成功。
- Cargo 可能同时取回 OpenAI 锁定的 V8 依赖和 Termux 构建所需的 V8 子模块。为 Git 缓存、vendor 副本和编译中间文件留出空间。若锁文件报版本冲突，先核对工作区版本重写，不要直接升级外部依赖。
- 若资源不足，请保留校验和，在具备足够资源且获授权的构建机上复现。此仓库不包含已编译包或临时缓存。

## 验收

在上述 `termux-packages` 目录内继续运行。检查两个文件的架构、Android 链接器和动态依赖。

```bash
set -euo pipefail
deb=output/codex_0.178.0_aarch64.deb
test "$(dpkg-deb -f "$deb" Package)" = codex
test "$(dpkg-deb -f "$deb" Version)" = 0.178.0
test "$(dpkg-deb -f "$deb" Architecture)" = aarch64
unpack=$(mktemp -d ./verify.XXXXXXXX)
dpkg-deb -x "$deb" "$unpack"
for name in codex codex-code-mode-host; do
    bin="$unpack/data/data/com.termux/files/usr/bin/$name"
    test -x "$bin"
    readelf -h "$bin" | grep AArch64
    readelf -lW "$bin" | grep -F /system/bin/linker64
    readelf -d "$bin" | grep NEEDED
done
sha256sum "$deb"
```

ELF 检查通过后，仍需在 Android ARM64 的 Termux 验证 `codex --version`、实际工具调用和 `codex --enable tui_dots` 下的 `/dot`。无需提供账号或凭证。
