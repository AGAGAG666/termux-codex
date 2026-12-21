import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
VERSION = json.loads((ROOT / "upstream.json").read_text())["codex"]
RS = Path(os.environ.get("CODEX_SNAPSHOT", ROOT / "upstream" / f"codex-rust-v{VERSION}")) / "codex-rs"


class Distribution(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / "output"
        self.env = dict(PATH=os.environ["PATH"], HOME=tmp.name, GITHUB_OUTPUT=str(self.output))
        for folder in ("patches", ".github/scripts", "locales"):
            shutil.copytree(ROOT / folder, self.root / folder)

    def run_script(self, name, *args, success=True):
        result = subprocess.run([sys.executable, "-I", f".github/scripts/{name}.py", *args],
                                cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result.stderr)

    def test_plan(self):
        workflows = self.root / ".github/workflows"
        workflows.mkdir()
        shutil.copy(ROOT / ".github/workflows/termux.yml", workflows)
        # The fake release API and local archive prevent all network use.
        for name, cmd in {
            "gh": 'case "$2" in *latest) echo "$RELEASE" ;; *) echo "$RECIPE" ;; esac',
            "curl": "cp fixture.tar.gz codex.tar.gz",
        }.items():
            path = self.root / name
            path.write_text(f"#!{shutil.which('bash')}\n{cmd}\n")
            path.chmod(0o700)
        revision = "b" * 40
        self.env.update(PATH=str(self.root) + os.pathsep + os.environ["PATH"], GITHUB_EVENT_NAME="schedule",
                        RECIPE=json.dumps([{"sha": revision}]))
        names = ["local-history", "composer-predictions", "empty-session-end", "account-switching", "android-voice"]
        files = ["patches/localization.patch", "locales/zh-CN.json", ".github/scripts/localize.py",
                 ".github/scripts/sync.py", ".github/workflows/termux.yml"]
        inputs = dict(codex="1.2.3", termux=revision,
                      patch_sha256=hashlib.sha256(b"".join((ROOT / f"patches/{n}.patch").read_bytes() for n in names)).hexdigest(),
                      build_inputs={f: hashlib.sha256((ROOT / f).read_bytes()).hexdigest() for f in files})
        (self.root / "upstream.json").write_text(json.dumps(inputs))
        for tag, pre in [("rust-v1.2.2", False), ("rust-v1.2.4-alpha", False), ("rust-v1.2.4", True)]:
            self.env["RELEASE"] = json.dumps(dict(tag_name=tag, prerelease=pre))
            self.run_script("sync", "plan", success=False)
        self.env["RELEASE"] = json.dumps(dict(tag_name="rust-v1.2.3", prerelease=False))
        self.run_script("sync", "plan")
        self.assertFalse(self.output.exists())
        self.env["RECIPE"] = json.dumps([{"sha": "c" * 40}])
        for name in files[2:]:
            with (self.root / name).open("a") as f:
                f.write("\n")
        self.run_script("sync", "plan")
        self.assertFalse(self.output.exists())

        with tarfile.open(self.root / "fixture.tar.gz", "w:gz") as archive:
            lock = b'[[package]]\nname = "v8"\n'
            for version in ("1.2.3", "1.2.4"):
                item = tarfile.TarInfo(f"codex-rust-v{version}/codex-rs/Cargo.lock")
                item.size = len(lock)
                archive.addfile(item, io.BytesIO(lock))
        for event, version, path, publish in [
            ("workflow_dispatch", "1.2.3", None, "false"),
            ("schedule", "1.2.4", None, "true"),
            ("push", "1.2.3", "patches/local-history.patch", "true"),
            ("schedule", "1.2.3", "locales/zh-CN.json", "true"),
            ("push", "1.2.3", "patches/localization.patch", "true"),
        ]:
            with self.subTest(event=event, version=version, path=path):
                self.env.update(GITHUB_EVENT_NAME=event, RELEASE=json.dumps(
                    dict(tag_name="rust-v" + version, prerelease=False)))
                if path:
                    (self.root / path).write_bytes(b"changed")
                self.run_script("sync", "plan")
                fields = dict(line.split("=", 1) for line in self.output.read_text().splitlines())
                self.assertEqual(fields["publish"], publish)
                self.assertEqual(json.loads(fields["candidate"])["termux"], "c" * 40)
                self.output.unlink()
                if path:
                    shutil.copyfile(ROOT / path, self.root / path)

        self.env.update(GITHUB_EVENT_NAME="workflow_dispatch", RELEASE="invalid", RECIPE="invalid")
        (self.root / "patches/android-voice.patch").write_bytes(b"pending feature")
        for mode in ("cold", "voice"):
            self.env["BENCHMARK"] = mode
            self.run_script("sync", "plan")
            fields = dict(line.split("=", 1) for line in self.output.read_text().splitlines())
            self.assertEqual(fields["publish"], "false")
            self.assertEqual(fields["termux"], revision)
            self.assertEqual(json.loads(fields["candidate"])["codex"], "1.2.3")
            self.output.unlink()

    def test_snapshot(self):
        old = self.root / "upstream/codex-rust-v1.2.3"
        old.mkdir(parents=True)
        (old / "keep").write_text("original")
        (self.root / "upstream.json").write_text(json.dumps({"codex": "1.2.3"}))
        self.env["CANDIDATE"] = json.dumps({"codex": "1.2.3"})
        self.run_script("sync", "snapshot")
        self.assertFalse(self.output.exists())
        self.assertFalse((self.root / "snapshot").exists())

        archive = self.root / "codex.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            item = tarfile.TarInfo("codex-rust-v1.2.4/codex-rs/Cargo.lock")
            item.size = 6
            tar.addfile(item, io.BytesIO(b"first\n"))
        candidate = dict(codex="1.2.4", sha256="0" * 64)
        self.env["CANDIDATE"] = json.dumps(candidate)
        self.run_script("sync", "snapshot", success=False)
        self.assertFalse(self.output.exists())
        self.assertFalse((self.root / "snapshot").exists())

        candidate["sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.env["CANDIDATE"] = json.dumps(candidate)
        self.run_script("sync", "snapshot", success=False)
        self.assertFalse(self.output.exists())
        self.assertEqual((old / "keep").read_text(), "original")
        shutil.rmtree(self.root / "snapshot")
        (self.root / "patches/snapshot-audit.patch").write_text(
            "--- a/codex-rs/Cargo.lock\n+++ b/codex-rs/Cargo.lock\n@@ -1 +1 @@\n-first\n+reviewed\n")
        self.run_script("sync", "snapshot")
        incoming = self.root / "snapshot/codex-rust-v1.2.4"
        self.assertEqual((incoming / "codex-rs/Cargo.lock").read_text(), "reviewed\n")
        self.assertEqual(self.output.read_text(),
                         "old=upstream/codex-rust-v1.2.3\nnew=snapshot/codex-rust-v1.2.4\n")
        self.assertEqual((old / "keep").read_text(), "original")

    def test_prepare(self):
        pkg = self.root / "termux-packages/packages/codex"
        pkg.mkdir(parents=True)
        script = pkg / "build.sh"
        digest = "a" * 64
        self.env["CANDIDATE"] = json.dumps(dict(codex="1.2.3", sha256=digest, serial=8))
        recipe = f'''TERMUX_PKG_VERSION="1.2.3"
TERMUX_PKG_REVISION=4
TERMUX_PKG_DEPENDS="git, libc++, openssl"
TERMUX_PKG_SHA256={digest}
termux_step_pre_configure() {{
\t__fetch_rusty_v8
\t__install_rusty_v8
}}
termux_step_make() {{
    make
}}
termux_step_make_install() {{
    make install
\t\ttarget/${{CARGO_TARGET_NAME}}/${{_folder}}/codex-code-mode-host
}}
'''
        for drift in (recipe.replace(digest, "b" * 64), recipe.replace("1.2.3", "1.3.0"),
                      recipe.replace("termux_step_make()", "changed()"), recipe + recipe):
            script.write_text(drift)
            self.run_script("sync", "prepare", success=False)
            self.assertFalse(self.output.exists())
        script.write_text(recipe)
        self.run_script("sync", "prepare")
        self.assertEqual(self.output.read_text(), "version=1.2.3-4.localhistory8\n")
        subprocess.run(["bash", "-n", script], check=True)
        prepared = script.read_text()
        self.assertIn('TERMUX_PKG_DEPENDS="git, libc++, openssl, libopus"', prepared)
        self.assertIn('cargo rustc -p codex-voice-host --bin codex-voice-host', prepared)
        self.assertIn('"${CARGO_TARGET_DIR:-target}"/${CARGO_TARGET_NAME}/${_folder}/codex-voice-host', prepared)
        self.assertIn('python3 "$builder/sync.py" source-times', prepared)
        self.assertIn('export CARGO_TARGET_DIR=', prepared)
        self.assertEqual((pkg / "localization.diff").read_bytes(), (ROOT / "patches/localization.patch").read_bytes())
        parts = ("local-history", "composer-predictions", "empty-session-end", "account-switching", "android-voice")
        self.assertEqual((pkg / "codex-local.diff").read_bytes(),
                         b"".join((ROOT / f"patches/{name}.patch").read_bytes() for name in parts))

    def test_source_times(self):
        src = self.root / "src"
        src.mkdir()
        unchanged = src / "lib.rs"
        edited = src / "voice.rs"
        unchanged.write_text("unchanged")
        self.env["CARGO_TARGET_DIR"] = str(self.root / "target")
        for index, content in enumerate(("one", "two", "one")):
            edited.write_text(content)
            os.utime(edited, (1, 1))
            os.utime(unchanged, (1, 1))
            subprocess.run([sys.executable, "-I", self.root / ".github/scripts/sync.py", "source-times"],
                           cwd=src, env=self.env, check=True)
            self.assertGreater(edited.stat().st_mtime, 1)
            if index == 0:
                original = unchanged.stat().st_mtime_ns
            self.assertEqual(unchanged.stat().st_mtime_ns, original)

    def test_scanner(self):
        src = self.root / "codex-rs/tui/src"
        src.mkdir(parents=True)
        (src / "slash_command.rs").write_text('fn description(self) { "New description" }')
        module = src / "resume_picker.rs"
        code = '''fn render() {
    const LABEL: &str = "Resume";
    let label = Span::raw("Resume");
    let other = Span::raw("New prompt");
    match id { "Resume" => tr("Resume"), _ => tr("Other") }
}
#[cfg(test)]
mod tests { fn check() { Span::raw("Resume"); } }
'''
        module.write_text(code)
        table = self.root / "test.json"
        invalid = {"{a} {b}": "{b} {a}", "Empty": " ", "Escape": "\x1b", "Type": 1}
        table.write_text(json.dumps({"Resume": "恢复", **invalid}))
        for _ in range(2):
            self.run_script("localize", "scan", table, self.output)
            report = json.loads(self.output.read_text())
            self.assertEqual(set(report["invalid"]), set(invalid))
            self.assertIn("slash_command.rs · New description", report["unmatched"])
            self.assertIn("resume_picker.rs · New prompt", report["unmatched"])
            self.assertEqual(module.read_text(), code.replace('raw("Resume")', 'raw(crate::localization::tr("Resume"))', 1))
        self.run_script("localize", "scan", "locales/zh-CN.json", self.output)
        self.assertEqual(json.loads(self.output.read_text())["invalid"], [])

    def test_installer(self):
        # Redirect the one absolute Termux prefix and expose only offline commands.
        script = (ROOT / "install.sh").read_text().replace("/data/data/com.termux/files/usr", '"$PREFIX"')
        tools = self.root / "bin"
        tools.mkdir()
        for name in ("sha256sum", "mktemp", "rm", "rmdir", "sed"):
            (tools / name).symlink_to(shutil.which(name))
        bash = shutil.which("bash")
        for name, body in {
            "dpkg": 'echo "$ARCH"',
            "apt": 'echo "$@" >> "$HOME/calls"',
            "codex": 'echo "$@" >> "$HOME/calls"; exit "$EXIT"',
            "curl": '''case "$*" in
    *latest) echo "releases/termux-$TAG" ;;
    *sha256*) printf 'abc' | sha256sum | sed "s|-$|${4%.sha256}|" > "$4" ;;
    *) printf %s "$PAYLOAD" > "$5" ;;
esac''',
        }.items():
            task = tools / name
            task.write_text(f"#!{bash}\n{body}\n")
            task.chmod(0o700)
        lib = self.root / "lib"
        lib.mkdir()
        self.env.update(PATH=str(tools), TMPDIR=str(self.root), PREFIX=str(self.root), TAG="1.2.3-0.localhistory8",
                        PAYLOAD="abc", ARCH="aarch64", EXIT="0")
        log = self.root / "calls"
        installed = ["update", "install -y ./codex_1.2.3-0.localhistory8_aarch64.deb", "--version"]
        for missing, change, expected, ok in [
            ("ssl", {}, [], False), ("crypto", {}, [], False),
            ("", dict(ARCH="x86_64"), [], False), ("", dict(TAG="preview"), ["update"], False),
            ("", dict(PAYLOAD="bad"), ["update"], False), ("", dict(EXIT="1"), installed, False),
            ("", {}, installed, True),
        ]:
            with self.subTest(missing=missing, change=change):
                for component in ("ssl", "crypto"):
                    path = lib / f"lib{component}.so.4"
                    path.touch()
                    if component == missing:
                        path.unlink()
                log.write_text("")
                run = subprocess.run([bash], input=script, text=True, capture_output=True,
                                     env=self.env | change, cwd=self.root)
                self.assertEqual(run.returncode == 0, ok, run.stderr)
                self.assertEqual(log.read_text().splitlines(), expected)
                self.assertFalse(list(self.root.glob("tmp.*")))


class Snapshot(unittest.TestCase):
    def test_fixture_layout(self):
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover",
                        "-s", RS / "tui/tools/ui_tree", "-p", "test_fixture_layout.py"], check=True)

    def test_object_decoders(self):
        tree = RS / "tui/src/ui_tree"
        types = tree.with_suffix(".rs").read_text()
        remote = re.findall(r'remote = "Self"[^;{}]*?\b(?:struct|enum) (\w+)', types)
        guards = re.findall(r'impl_object_serde!\((\w+)', (tree / "decode.rs").read_text())
        self.assertIn("UiNode", remote)
        self.assertCountEqual(remote, guards)
        for path in [tree.with_suffix(".rs"), *tree.rglob("*.rs")]:
            self.assertNotRegex(path.read_text(), r'\b(?:' + "|".join(remote) + r')::deserialize\(')
        manifest = (tree / "ui-extensions-versioning.json").read_bytes()
        self.assertEqual(manifest, (RS / "skills/src/assets/samples/create-statusline/references/ui-extensions-versioning.json").read_bytes())
        self.assertIn(f'UI_EXTENSIONS_VERSION: u32 = {json.loads(manifest)["version"]};', types)

    def test_no_additional_sleep_or_timeout_calls(self):
        host = RS / "code-mode-host"
        limits = {"tests/grpc.rs": 28, "tests/grpc_notifications.rs": 12, "tests/grpc_tcp.rs": 6,
                  "tests/grpc_timing.rs": 9, "tests/settled.rs": 2, "tests/stdio.rs": 16,
                  "tests/support/host.rs": 1, "src/grpc/robustness_tests.rs": 10, "src/grpc/service_tests.rs": 5,
                  "tests/grpc/admission_tests.rs": 2, "tests/grpc/image_cancellation_tests.rs": 3,
                  "tests/grpc/network_policy_tests.rs": 2, "tests/grpc/process_metrics_tests.rs": 1,
                  "tests/grpc/session_recovery_tests.rs": 1}
        for path in host.rglob("*.rs"):
            if "test" in str(path.relative_to(host)):
                count = len(re.findall(r'\b(?:sleep|timeout)\s*\(', path.read_text()))
                self.assertLessEqual(count, limits.get(path.relative_to(host).as_posix(), 0), path.name)

    def test_reduced_trace_schema(self):
        trace = RS / "rollout-trace/src"
        bundle = (trace / "bundle.rs").read_text()
        version = re.search(r"REDUCED_TRACE_SCHEMA_VERSION: u32 = (\d+);", bundle)[1]
        # Pin reduced public fields and serde attributes, excluding raw events and method bodies.
        shape = []
        for module in sorted((trace / "model").glob("*.rs")):
            source = re.sub(r"//.*", "", module.read_text())
            shape.extend(re.findall(r"(?ms)^pub (?:struct|enum) \w+ \{.*?^\}|^pub (?:type|struct) [^;]+;|#\[serde\([^]]+\)\]", source))
        digest = hashlib.sha256("".join("".join(shape).split()).encode()).hexdigest()
        self.assertEqual((version, digest), ("4", "c059fa6f1097e2eadf2575fee0bbf5b6f80cf041a277b0081d9effb2cebc4d17"),
                         "Review the reduced model and bump REDUCED_TRACE_SCHEMA_VERSION on wire changes")
