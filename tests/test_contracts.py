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
