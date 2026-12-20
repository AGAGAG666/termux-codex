import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
# This is the external container boundary. The real build driver reads and writes its own files.
BUILDER = r"""
from pathlib import Path
import json, os, sys
state = Path("../.cargo-cache/localization")
with Path("calls").open("a") as log:
    print(json.dumps(sys.argv[1:]), file=log)
if "-f" in sys.argv:
    sys.exit(int(os.environ["REBUILD"]))
marker, scan = json.loads(os.environ["RESULT"])
if marker is not None:
    (state / "retry").write_text(marker + "\n")
if scan is not None:
    (state / "scan.json").write_text(scan)
sys.exit(int(os.environ["RETURN"]))
"""
SCAN = {"status": "bilingual", "invalid": ["bad"], "unmatched": ["A", "B"]}
COMMAND = ["./build-package.sh", "-a", "aarch64", "-I", "-j", "3"]


def exercise(root, program, marker, scan, code, rebuild=0):
    state = root / ".cargo-cache/localization"
    state.mkdir(parents=True)
    (state / "retry").write_text("patch_conflict\n")
    (state / "scan.json").write_text(json.dumps(dict(SCAN, unmatched=["stale"])))
    (state / "keep").write_bytes(b"keep")
    package = root / "termux-packages"
    script = package / "scripts/run-docker.sh"
    script.parent.mkdir(parents=True)
    script.write_text(f"#!{sys.executable}\n" + BUILDER)
    script.chmod(stat.S_IRWXU)
    report = root / "localization.json"
    report.write_text('{"stale":true}')
    output = root / "outputs"
    output.write_text("previous=ok\n")
    proc = subprocess.run(
        [sys.executable, "-I", str(program), "build"], cwd=root, timeout=12,
        env=dict(PATH=os.environ["PATH"], HOME=str(root), GITHUB_OUTPUT=str(output),
                 RETURN=str(code), REBUILD=str(rebuild), RESULT=json.dumps([marker, scan])),
        capture_output=True, text=True,
    )
    calls = package / "calls"
    rows = output.read_text().splitlines()
    return dict(success=proc.returncode == 0,
                calls=[json.loads(row) for row in calls.read_text().splitlines()] if calls.exists() else [],
                kept=(state / "keep").exists() and (state / "keep").read_bytes() == b"keep",
                report=json.loads(report.read_text()) if report.exists() else None,
                output=[json.loads(row[13:]) if row.startswith("localization=") else row for row in rows])


class BuildContract(unittest.TestCase):
    def check_case(self, marker, scan, code, retry, success, rebuild=0):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copytree(ROOT / "patches", root / "patches")
            observed = exercise(root, ROOT / ".github/scripts/sync.py", marker, scan, code, rebuild)
        expected = expected_result(marker, retry, success)
        self.assertEqual(observed, expected)

    def test_build(self):
        for name, args in CASES.items():
            with self.subTest(name=name):
                self.check_case(*args)


def expected_result(marker, retry, success):
    calls = [COMMAND + ["codex"]]
    if retry:
        calls.append(COMMAND + ["-f", "codex"])
    report = None
    output = ["previous=ok"]
    if success:
        report = dict(SCAN)
        if retry:
            report.update(status="fallback", reason=marker)
            if marker != "build_failed":
                report.update(invalid=[], unmatched=[])
        output.append(dict(report, invalid=len(report["invalid"]), unmatched=len(report["unmatched"])))
    return dict(success=success, calls=calls, kept=True, report=report, output=output)


CASES = {
    "bilingual": (None, json.dumps(SCAN), 0, False, True),
    "unrelated": (None, None, 3, False, False),
    "patch": ("patch_conflict", None, 4, True, True),
    "scan": ("scan_failed", "{", 4, True, True),
    "compile": ("build_failed", json.dumps(SCAN), 4, True, True),
    "retry_failure": ("patch_conflict", None, 4, True, False, 5),
    "unknown": ("unknown", json.dumps(SCAN), 6, False, False),
    "blank": ("", json.dumps(SCAN), 6, False, False),
    "incomplete_scan": ("build_failed", "{}", 4, False, False),
    "invalid_scan": (None, '{"status":"bilingual","invalid":"x","unmatched":[]}', 0, False, False),
    "missing_scan": ("build_failed", None, 4, False, False),
}
