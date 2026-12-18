#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

install_codex() {
    if [[ ${PREFIX:-} != /data/data/com.termux/files/usr || $(dpkg --print-architecture) != aarch64 ]]; then
        echo '此安装包仅支持 ARM64 Termux。' >&2
        exit 1
    fi

    releases=https://github.com/AGAGAG666/termux-codex/releases
    latest=$(curl -fsSL -o /dev/null -w '%{url_effective}' "$releases/latest")
    version=${latest##*/termux-}
    if [[ ! $version =~ ^[0-9]+\.[0-9]+\.[0-9]+-[0-9]+\.localhistory[0-9]+$ ]]; then
        echo '未能识别最新的 Termux Codex 版本。' >&2
        exit 1
    fi

    deb="codex_${version}_aarch64.deb"
    url="$releases/download/termux-$version/$deb"
    dir=$(mktemp -d)
    trap 'for f in "$dir/$deb" "$dir/$deb.sha256"; do
        if [[ -f $f ]]; then rm -- "$f"; fi
    done; rmdir "$dir"' EXIT
    cd "$dir"
    echo "正在下载 Termux Codex $version"
    curl -fsSL "$url.sha256" -o "$deb.sha256"
    curl -fL --progress-bar "$url" -o "$deb"
    if [[ $(sha256sum "$deb") != "$(<"$deb.sha256")" ]]; then
        echo 'SHA-256 校验失败，已停止安装。' >&2
        exit 1
    fi
    echo 'SHA-256 校验通过。'
    if ! command -v git >/dev/null; then
        apt update
    fi
    apt install -y "./$deb"
}

install_codex
