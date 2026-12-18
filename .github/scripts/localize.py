"""Prepare display literals in the patched TUI and maintain the localization report."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

# Restrict automatic wrapping to display expressions in known UI modules. Wire values,
# Rust patterns, format strings, const items and dynamic values stay in their original form.
USAGE_UI = set("""
analytics/activity_chart analytics/chart analytics/chat_panel analytics/chats analytics/chrome
analytics/controls analytics/dashboard analytics/data analytics/normalize analytics/plan_panel
analytics/render analytics/sections analytics/summary_panel analytics/task_panel analytics/tasks
chatwidget/reset_credits chatwidget/usage
""".split())
UI = """
app/account_menu app/account_menu/picker app/agent_center/render app/agent_center/rows
app/agent_center/hints app/agents_overview_view app/dots/directory app/dots/history
app/dots/images app/dots/replies app/dots/sending app/session_picker app/daemon_menu
app/statusline_picker app/tui_mode_picker app/workspace_hud app/exit_summary
bottom_pane/status_surface_preview bottom_pane/app_link_view bottom_pane/approval_overlay bottom_pane/async_questions/render
bottom_pane/cloud_feedback_consent bottom_pane/command_popup bottom_pane/experimental_features_view
bottom_pane/feedback_note_view bottom_pane/feedback_view bottom_pane/file_search_popup
bottom_pane/footer bottom_pane/hooks_browser_render bottom_pane/hooks_browser_view
bottom_pane/list_selection_view bottom_pane/mcp_server_elicitation bottom_pane/memories_settings_view
bottom_pane/mentions_v2/footer bottom_pane/mentions_v2/popup bottom_pane/mentions_v2/render
bottom_pane/mentions_v2/search_mode bottom_pane/multi_select_picker bottom_pane/popup_consts
bottom_pane/request_user_input/mod bottom_pane/request_user_input/render
bottom_pane/selection_popup_common bottom_pane/selection_row_layout bottom_pane/shortcut_hud
bottom_pane/shortcut_overlay bottom_pane/skill_popup bottom_pane/skills_toggle_view
bottom_pane/status_line_setup bottom_pane/title_setup bottom_pane/user_verification
bottom_pane/warnings_view_render chatwidget/backend_banners chatwidget/cloud_plugins
chatwidget/connectors chatwidget/copy_picker chatwidget/goal_menu chatwidget/interaction
chatwidget/luna_reserve_model chatwidget/misalignment_policy chatwidget/model_popup_state
chatwidget/model_popups chatwidget/permission_discovery chatwidget/permission_popups
chatwidget/permissions_menu chatwidget/pets chatwidget/plan_implementation chatwidget/plugin_catalog
chatwidget/plugins chatwidget/quick_dials chatwidget/realtime_settings chatwidget/review_popups
chatwidget/session_model_selection chatwidget/settings chatwidget/skills chatwidget/status_view
chatwidget/transcript_export chatwidget/tui_mode_picker chatwidget/worktree_picker
config_panel/mod config_panel/render dot/reactions dot/replies dot/session exec_cell/render
history_cell/approvals history_cell/computer_activity history_cell/dynamic history_cell/exec
history_cell/hook_cell history_cell/mcp history_cell/notices history_cell/patches history_cell/plans
history_cell/request_user_input history_cell/search history_cell/separators history_cell/session
history_cell/warnings onboarding/auth onboarding/auth/headless_chatgpt_login onboarding/bedrock
onboarding/gateway onboarding/gcp onboarding/onboarding_screen onboarding/trust_directory
onboarding/welcome pets/picker resume_picker sidebar_chooser status/card status/rate_limits
status_indicator_widget theme_picker
""".split()

LITERAL = re.compile(r'"(?:[^"\\\n]|\\.)*"')
FIELDS = re.compile(r"\{[^{}]*\}")
DISPLAY = re.compile(
    r"(?:\b(?:title|subtitle|name|label|action|description|selected_description|search_placeholder|"
    r"wide_label|compact_label):\s*(?:Some\(|String::from\()?|"
    r"(?:Span|Line|Paragraph|Text)::(?:from|raw|styled|new)\(|"
    r"(?:spans|line|lines|header|footer|hints)\.push(?:_span)?\()$"
)
STYLE = re.compile(r"\.(?:dim|bold|set_style|underlined|italic|cyan|green|yellow|red|gray)\(")
NOTICE = re.compile(r"^(?:[A-Z][a-z]+ )+[a-zA-Z][^{}]*$")
# Limit expression arms to renderers. Never wrap a match pattern or a command ID.
RENDERERS = set("""
app/account_menu app/account_menu/picker app/agent_center/render app/agent_center/rows
app/agents_overview_view app/dots/directory app/workspace_hud bottom_pane/status_line_setup
bottom_pane/title_setup bottom_pane/status_surface_preview bottom_pane/shortcut_overlay
bottom_pane/command_popup bottom_pane/footer chatwidget/status_view config_panel/render
resume_picker onboarding/auth onboarding/trust_directory dot/session exec_cell/render
""".split())
FUNCTION = re.compile(r"^(\s*)(?:pub(?:\([^)]*\))? )?(?:async )?fn \w+")
TESTS = re.compile(r"#\[cfg\(test\)\]\s*(?:pub\S* )?mod tests\b")


def scan(dictionary, report):
    src = Path("codex-rs/tui/src")
    entries = json.loads(dictionary.read_text())
    invalid = [k for k, v in entries.items() if not isinstance(v, str) or not v.strip()
               or FIELDS.findall(k) != FIELDS.findall(v)
               or re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", v)]
    missing = set()
    descriptions = (src / "slash_command.rs").read_text().split("fn description(self)", 1)[-1].split("fn command(")[0]
    for literal in LITERAL.findall(descriptions):
        key = literal[1:-1]
        if key not in entries and " " in key and "语言" not in key:
            missing.add("slash_command.rs · " + key)

    matches = 0
    for module in [*UI, *sorted(USAGE_UI)]:
        path = src / (module + ".rs")
        if not path.is_file():
            missing.add(module + ".rs · module moved")
            continue
        source = path.read_text()
        tests = TESTS.search(source)
        head = source[:tests.start()] if tests else source
        result = []
        indent = None
        for line in head.splitlines(keepends=True):
            if start_fn := FUNCTION.match(line):
                indent = start_fn[1]
            if indent is None or line.rstrip() == indent + "}":
                indent = None
                result.append(line)
                continue
            if line.lstrip().startswith(("//", "#", "const ", "pub const ", "static ")):
                result.append(line)
                continue
            start = 0
            for hit in LITERAL.finditer(line):
                key = hit[0][1:-1]
                before = line[:hit.start()].rstrip()
                after = line[hit.end():]
                if module == "bottom_pane/footer" and key in (" to cycle", " to switch", " to close", " to stop & leave", " to archive", " for side"):
                    continue
                if module == "status/card" and key in ("Directory", "Limits", "Warning", "Read Only"):
                    continue
                # Keep the static action slices constant. Their labels are translated at render time.
                if module == "history_cell/notices" and key in ("Learn more", "Apply for Daybreak", "Trusted Access"):
                    continue
                if before.endswith(("tr(", "render(")) or after.lstrip().startswith(("=>", "|")):
                    continue
                if module == "analytics/normalize" and not before.endswith("=>"):
                    continue
                if module in ("analytics/chats", "analytics/tasks") and before.endswith(("Err(", ".ok_or(")):
                    continue
                if module not in USAGE_UI and key in ("Skills", "Fast", "credits", "all"):
                    continue
                display = DISPLAY.search(before) or STYLE.match(after)
                if module in USAGE_UI and "{" not in key and not before.endswith("format!("):
                    display = display or key.lstrip()[:1].isupper() or key in entries
                phrase = (" " in key.strip() or key[:1].isupper()) and not before and (
                    after.strip() in ("", ",", ".into(),", ".to_string(),", ".into()", ".to_string()")
                )
                arm = module in RENDERERS and (
                    before.endswith(("=>", "=> (", "else {", "if compact {"))
                    or not before and not after.strip()
                )
                hint = module == "app/agent_center/hints" and (
                    (before.endswith(",") or not before or before.endswith("=>"))
                    and not key.startswith(("next_", "previous_", "new_", "toggle_"))
                )
                if not (display or phrase or arm or hint):
                    continue
                if key in entries and key not in invalid and "{" not in key and "\\" not in key:
                    result.extend([line[start:hit.start()], "crate::localization::tr(" + hit[0] + ")"])
                    start = hit.end()
                    matches += 1
                elif display and key not in entries and NOTICE.match(key) and not re.search(r"(?i)failed|unavailable|unable to|could not|invalid|can.t be shown|already exists|did not provide", key):
                    missing.add(module + ".rs · " + key)
            result.append(line[start:])
        updated = "".join(result) + source[len(head):]
        if updated != source:
            path.write_text(updated)
    data = dict(status="bilingual", unmatched=sorted(missing), invalid=invalid)
    report.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(f"UI literals wrapped: {matches}, candidates for review: {len(missing)}, invalid: {len(invalid)}")


def issue(report):
    data = json.loads(report.read_text())
    repo = os.environ["GITHUB_REPOSITORY"]
    endpoint = f"repos/{repo}/issues"
    marker = "<!-- termux-codex-localization -->"
    problems = data["status"] == "fallback" or data["unmatched"] or data["invalid"]
    pages = subprocess.check_output([
        "gh", "api", "--paginate", "--slurp",
        endpoint + "?state=all&creator=github-actions%5Bbot%5D&per_page=100",
    ])
    current = next((item for page in json.loads(pages) for item in page
                    if "pull_request" not in item and (item.get("body") or "").startswith(marker)), None)
    if not current and not problems:
        return
    link = f"{os.environ['GITHUB_SERVER_URL']}/{repo}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    summary = [marker, f"Codex {os.environ['CODEX_VERSION']} · [构建记录及完整报告]({link})"]
    if data["status"] == "fallback":
        summary.append("本次构建回退到英文定制版，原因记录为 " + data["reason"])
    if not problems:
        summary.append("本次扫描未发现待处理条目。")
    for key, title in [("unmatched", "待核对的界面文案"), ("invalid", "词典异常")]:
        rows = data[key]
        if rows:
            summary.append(f"### {title}（{len(rows)}）")
            summary.extend("- [ ] \x60" + row[:260].replace("\x60", "'").replace("\n", " ") + "\x60" for row in rows[:60])
            if len(rows) > 60:
                summary.append("其余条目见构建附件 localization-report。")
    payload = {"body": "\n\n".join(summary)}
    if current:
        endpoint += f"/{current['number']}"
        payload["state"] = "open" if problems else "closed"
    if not current:
        payload["title"] = "🌐 Localization Tracker"
    subprocess.run(["gh", "api", "--silent", "--method", "PATCH" if current else "POST",
                    endpoint, "--input", "-"], input=json.dumps(payload).encode(), check=True)


if __name__ == "__main__":
    {"scan": scan, "issue": issue}[sys.argv[1]](*map(Path, sys.argv[2:]))
