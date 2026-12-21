"""Resolve a stable Codex release and adapt its Termux recipe for the ARM64 build."""
from collections import deque
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import tomllib

patches = (
    "local-history.patch",
    "composer-predictions.patch",
    "empty-session-end.patch",
    "account-switching.patch",
    "android-voice.patch",
)
recipe = Path("termux-packages/packages/codex/build.sh")
localization = {
    "localization.diff": Path("patches/localization.patch"),
    "zh-CN.json": Path("locales/zh-CN.json"),
    "localize.py": Path(".github/scripts/localize.py"),
}


def api(endpoint):
    return json.loads(subprocess.check_output(["gh", "api", "repos/" + endpoint]))


def feature_patch():
    return b"".join(Path("patches", name).read_bytes() for name in patches)


def plan():
    record = Path("upstream.json")
    previous = json.loads(record.read_text()) if record.exists() else {}
    benchmark = os.environ.get("BENCHMARK") in ("cold", "voice")
    latest = (dict(tag_name="rust-v" + previous["codex"], prerelease=False) if benchmark
              else api("openai/codex/releases/latest"))
    tag = latest["tag_name"]
    if latest["prerelease"] or not re.fullmatch(r"rust-v\d+\.\d+\.\d+", tag):
        sys.exit(f"Unexpected stable release: {tag}")
    version = tag.removeprefix("rust-v")
    inputs = dict(codex=version, patch_sha256=hashlib.sha256(feature_patch()).hexdigest())
    inputs["build_inputs"] = {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (*localization.values(), Path(".github/scripts/sync.py"), Path(".github/workflows/termux.yml"))
    }
    if previous and tuple(map(int, version.split("."))) < tuple(map(int, previous["codex"].split("."))):
        sys.exit("Refusing a Codex downgrade")
    publish = not benchmark and (
        version != previous.get("codex")
        or inputs["patch_sha256"] != previous.get("patch_sha256")
        or any(previous["build_inputs"].get(path) != inputs["build_inputs"][path]
               for path in ("patches/localization.patch", "locales/zh-CN.json"))
    )
    if not publish and os.environ["GITHUB_EVENT_NAME"] != "workflow_dispatch":
        print("Codex, feature patches and translations are unchanged.")
        return
    termux = previous["termux"] if benchmark else api("termux/termux-packages/commits?path=packages/codex&per_page=1")[0]["sha"]
    if not re.fullmatch("[0-9a-f]{40}", termux):
        sys.exit("Invalid Termux revision")
    serial = previous.get("serial", 2) + 1
    source = f"https://codeload.github.com/openai/codex/tar.gz/refs/tags/{tag}"
    archive = Path("codex.tar.gz")
    subprocess.run(["curl", "-fsSL", "--retry", "2", source, "-o", archive], check=True)
    lock = subprocess.check_output(["tar", "xOf", archive, f"codex-{tag}/codex-rs/Cargo.lock"])
    v8 = next(p for p in tomllib.loads(lock.decode())["package"] if p["name"] == "v8")
    candidate = dict(**inputs, termux=termux, serial=serial, source=source,
                     sha256=hashlib.sha256(archive.read_bytes()).hexdigest())
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("publish=" + str(publish).lower(), file=out)
        print("candidate=" + json.dumps(candidate), file=out)
        print("termux=" + termux, file=out)
        print("lock=" + hashlib.sha256(lock).hexdigest(), file=out)
        print("v8=" + hashlib.sha256(json.dumps(v8, sort_keys=True).encode()).hexdigest(), file=out)
    print(f"Codex {version}, Termux {termux}, localhistory{serial}")


def snapshot():
    info = json.loads(os.environ["CANDIDATE"])
    previous = json.loads(Path("upstream.json").read_text())["codex"]
    version = info["codex"]
    if version == previous:
        return
    if not all(re.fullmatch(r"\d+\.\d+\.\d+", v) for v in (previous, version)):
        sys.exit("Invalid snapshot version")
    old = Path("upstream", f"codex-rust-v{previous}")
    if list(old.parent.glob("codex-rust-v*")) != [old]:
        sys.exit("Expected exactly the snapshot recorded in upstream.json")

    archive = Path("codex.tar.gz")
    if not archive.exists():
        subprocess.run(["curl", "-fsSL", "--retry", "2", info["source"], "-o", archive], check=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != info["sha256"]:
        sys.exit("Snapshot archive checksum mismatch")

    # Keep the incoming tree outside upstream until the publish job commits it.
    stage = Path("snapshot")
    stage.mkdir()
    incoming = stage / f"codex-rust-v{version}"
    with tarfile.open(archive) as source:
        source.extractall(stage, filter="data")
    if list(stage.iterdir()) != [incoming] or not (incoming / "codex-rs/Cargo.lock").is_file():
        sys.exit("Unexpected Codex source tree")
    subprocess.run(["git", "apply", "--no-index", f"--directory={incoming}",
                    "patches/snapshot-audit.patch"], check=True)
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print(f"old={old}", file=out)
        print(f"new={incoming}", file=out)


def source_times():
    # Cargo compares local inputs to dep-info timestamps. Extraction and patching
    # can both reset mtimes, even when the bytes are identical (or reverted).
    target = Path(os.environ["CARGO_TARGET_DIR"])
    target.mkdir(parents=True, exist_ok=True)
    manifest = target / "termux-sources.json"
    previous = json.loads(manifest.read_text()) if manifest.exists() else {}
    current = {}
    changed = 0
    for path in Path(".").rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        old = previous.get(str(path))
        if old and old[0] == digest:
            os.utime(path, ns=(old[1], old[1]))
            current[str(path)] = old
            continue
        path.touch()
        current[str(path)] = (digest, path.stat().st_mtime_ns)
        changed += 1
    manifest.write_text(json.dumps(current))
    print(f"Rust inputs: {len(current) - changed} unchanged, {changed} new or modified")


def prepare():
    info = json.loads(os.environ["CANDIDATE"])
    text = recipe.read_text()
    version = info["codex"]
    official = re.search(r'^TERMUX_PKG_VERSION="([0-9.]+)"$', text, re.M)[1]
    if tuple(map(int, official.split("."))) > tuple(map(int, version.split("."))):
        sys.exit("Termux is ahead of the stable Codex release")
    digest = re.search(r'^TERMUX_PKG_SHA256="?([0-9a-f]{64})"?$', text, re.M)[1]
    if official == version and digest != info["sha256"]:
        sys.exit("The source archive does not match the Termux checksum")
    revision = re.search(r'^TERMUX_PKG_REVISION="?(\d+)"?$', text, re.M)
    base = revision[1] if revision and official == version else "0"
    suffix = f"{base}.localhistory{info['serial']}"
    text = re.sub(r"^TERMUX_PKG_REVISION=.*\n", "", text, flags=re.M)
    text = text.replace(f'TERMUX_PKG_VERSION="{official}"',
                        f'TERMUX_PKG_VERSION="{version}"\nTERMUX_PKG_REVISION={suffix}')
    text = text.replace(digest, info["sha256"])
    (recipe.parent / "codex-local.diff").write_bytes(feature_patch())
    shutil.copyfile(__file__, recipe.parent / "sync.py")
    for name, path in localization.items():
        shutil.copyfile(path, recipe.parent / name)
    # Keep Termux's own source patches, vendoring, build flags and package layout.
    deps = re.search(r'^TERMUX_PKG_DEPENDS="([^"]*)"$', text, re.M)
    if not deps or "libopus" in deps[1].split(", "):
        sys.exit("Review Termux voice dependencies")
    helper = "\t\ttarget/${CARGO_TARGET_NAME}/${_folder}/codex-code-mode-host"
    hooks = {
        deps[0]: f'TERMUX_PKG_DEPENDS="{deps[1]}, libopus"',
        helper: helper + " " + helper.strip().replace("codex-code-mode-host", "codex-voice-host"),
        "termux_step_pre_configure() {": """termux_step_pre_configure() {
    patch --batch --forward --fuzz=0 -p1 < "$TERMUX_PKG_BUILDER_DIR/codex-local.diff"
    export CARGO_NET_GIT_FETCH_WITH_CLI=true""",
        "\t__fetch_rusty_v8": """    local cache="$HOME/.cargo/termux-v8"
    if [[ -s "$cache/lib/librusty_v8.a" && -s "$cache/include/librusty_v8/src_binding.rs" ]]; then
        cp -a "$cache/." "$TERMUX_PKG_TMPDIR/rusty_v8_prefix/"
        echo "Reusing cached Android ARM64 V8"
        return
    fi
    __fetch_rusty_v8""",
        "\t__install_rusty_v8": '''    __install_rusty_v8
    cp -R "$TERMUX_PKG_TMPDIR/rusty_v8_prefix/." "$cache/"''',
        "termux_step_make() {": """termux_step_make() {
    local builder="$TERMUX_PKG_BUILDER_DIR"
    local retry="$HOME/.cargo/localization/retry"
    if [[ ! -f "$retry" ]]; then
        (
            cd ..
            echo patch_conflict > "$retry"
            patch --batch --forward --fuzz=0 -p1 < "$builder/localization.diff"
            echo scan_failed > "$retry"
            cp "$builder/zh-CN.json" codex-rs/tui/src/zh-CN.json
            python3 "$builder/localize.py" scan "$builder/zh-CN.json" "$HOME/.cargo/localization/scan.json"
            echo build_failed > "$retry"
        )
        local abi
        abi=$({ rustc -vV; $CC --version; sha256sum "$TERMUX_PREFIX"/lib/lib{ssl,crypto,opus}.so; } | sha256sum)
        export CARGO_TARGET_DIR="$HOME/.cargo/termux-target/${abi%% *}"
        python3 "$builder/sync.py" source-times
    fi""",
        "termux_step_make_install() {": '''termux_step_make_install() {
    rm -f "$HOME/.cargo/localization/retry"
    local profile=release
    if [[ "$TERMUX_DEBUG_BUILD" == true ]]; then
        profile=dev
    fi
    cargo rustc -p codex-voice-host --bin codex-voice-host --profile "$profile" --jobs 2 --target "$CARGO_TARGET_NAME" -- -C "link-arg=-Wl,-rpath,$TERMUX_PREFIX/lib"''',
    }
    for anchor, replacement in hooks.items():
        if text.splitlines().count(anchor) != 1:
            sys.exit(f"Termux build hook changed: {anchor}")
        text = text.replace("\n" + anchor + "\n", "\n" + replacement + "\n")
    text = text.replace("target/${CARGO_TARGET_NAME}/${_folder}/",
                        '"${CARGO_TARGET_DIR:-target}"/${CARGO_TARGET_NAME}/${_folder}/')
    recipe.write_text(text)
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print(f"version={version}-{suffix}", file=out)


def build():
    command = ["./scripts/run-docker.sh", "./build-package.sh", "-a", "aarch64", "-I", "-j", "3"]
    state = Path(".cargo-cache/localization")
    retry = state / "retry"
    scan = state / "scan.json"
    report = Path("localization.json")
    for path in (retry, scan, report):
        path.unlink(missing_ok=True)
    result = subprocess.run([*command, "codex"], cwd="termux-packages")
    reason = retry.read_text().strip() if result.returncode and retry.is_file() else None
    if result.returncode and reason not in ("patch_conflict", "scan_failed", "build_failed"):
        result.check_returncode()
    data = dict(unmatched=[], invalid=[])
    if reason not in ("patch_conflict", "scan_failed"):
        data = json.loads(scan.read_text())
        if data.get("status") != "bilingual" or not all(
            isinstance(data.get(key), list) for key in ("unmatched", "invalid")
        ):
            sys.exit("Invalid localization scan report")
    if reason:
        print(f"::warning::Localization {reason}. Rebuilding with the feature patches only.", flush=True)
        data.update(status="fallback", reason=reason)
        # A fresh Termux build clears the source, target and packaging directories before extraction.
        subprocess.run([*command, "-f", "codex"], cwd="termux-packages", check=True)
    report.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    for key in ("unmatched", "invalid"):
        data[key] = len(data[key])
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("localization=" + json.dumps(data), file=out)


def progress():
    # Only send recognized milestones to Checks. Raw build output stays in the Actions log.
    recent = deque(maxlen=12)
    started = time.monotonic()
    done = threading.Event()
    mode = "Bilingual"
    milestones = re.compile(
        r"Compiling [a-zA-Z0-9_-]+ v[0-9.]+|error\[E\d{4}\]|Finished `release` profile"
        r"|Reusing cached Android ARM64 V8|UI literals wrapped: \d+"
        r"|::warning::Localization (patch_conflict|scan_failed|build_failed)"
    )

    def report():
        endpoint = f"repos/{os.environ['GITHUB_REPOSITORY']}/check-runs"
        run = os.environ["GITHUB_RUN_ID"]
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        payload = dict(name="Termux build progress", head_sha=revision,
                       status="in_progress", external_id=run,
                       details_url=f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{run}")
        method = "POST"
        while True:
            final = done.is_set()
            elapsed = int(time.monotonic() - started)
            payload["output"] = dict(title=f"{mode} · {elapsed // 60}m {elapsed % 60}s",
                                     summary="```text\n" + "\n".join(list(recent)) + "\n```")
            result = subprocess.run(["timeout", "12s", "gh", "api", "-X", method, endpoint,
                                     "--input", "-", "--jq", ".id"],
                                    input=json.dumps(payload), text=True, stdout=subprocess.PIPE)
            if result.returncode:
                print("::warning::Could not update build progress. See the Actions log.")
                return
            if method == "POST":
                check = int(result.stdout)
                with open(os.environ["GITHUB_OUTPUT"], "a") as out:
                    print(f"progress_id={check}", file=out)
                endpoint += f"/{check}"
                method = "PATCH"
                payload = {}
            if final:
                return
            done.wait(30)

    worker = threading.Thread(target=report)
    worker.start()
    for line in sys.stdin:
        sys.stdout.write(line)
        if match := milestones.match(line.lstrip()):
            if match[1]:
                mode = f"English fallback ({match[1]})"
            recent.append(f"{time.strftime('%H:%M:%S UTC', time.gmtime())}  {match[0]}")
    done.set()
    worker.join()


{"plan": plan, "snapshot": snapshot, "prepare": prepare, "build": build,
 "progress": progress, "source-times": source_times}[sys.argv[1]]()
