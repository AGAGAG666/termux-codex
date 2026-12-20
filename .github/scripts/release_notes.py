"""Render changes since the last published Termux package."""
import json
import os
import subprocess
import sys


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


base, head = sys.argv[1:]
old, new = (json.loads(git("show", f"{ref}:upstream.json")) for ref in (base, head))
changes = []
if old["codex"] != new["codex"]:
    changes.append(f"Codex 从 {old['codex']} 升至 [{new['codex']}](https://github.com/openai/codex/releases/tag/rust-v{new['codex']})")
if old["termux"] != new["termux"]:
    changes.append(f"更新 Termux 构建配方 [`{old['termux'][:7]}` → `{new['termux'][:7]}`](https://github.com/termux/termux-packages/compare/{old['termux']}...{new['termux']})")

paths = git("diff", "--name-only", base, head, "--", "patches", "locales", "install.sh",
            ".github/scripts", ".github/workflows/termux.yml").splitlines()
if paths:
    subjects = git("log", "--reverse", "--format=%s", f"{base}..{head}", "--", *paths)
    changes.extend(dict.fromkeys(subjects.splitlines()))

status = new.get("localization", {}).get("status")
if status == "fallback":
    changes.append("本次构建回退到英文界面")
elif status == "bilingual" and old.get("localization", {}).get("status") == "fallback":
    changes.append("恢复中英文界面切换")

print(f"## 相比 {old['package']} 的变化\n")
for change in changes or ["同版重新构建，源码版本、配方和本地构建文件均未变化"]:
    print(f"- {change}")
repo = os.environ["GITHUB_SERVER_URL"] + "/" + os.environ["GITHUB_REPOSITORY"]
print(f"\n[查看差异]({repo}/compare/{base}...termux-{new['package']}) · "
      f"[构建记录]({repo}/actions/runs/{os.environ['GITHUB_RUN_ID']})")
