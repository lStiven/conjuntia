#!/usr/bin/env python3
"""PreToolUse policy guard for Claude Code (not a security sandbox).

Blocks commands that bypass the mandatory checks or are hard to undo, reads of
secret files through the shell, and agent writes to protected files. Exit code 2
denies the tool call and shows the reason to Claude. Permissions, the pre-push
hook and CI remain the primary controls.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(
    os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2]
).resolve()

SHELL_TOOLS = {"Bash", "PowerShell"}
EDIT_TOOLS = {"Edit", "Write", "NotebookEdit"}
GIT_PREFIX = r"\bgit(?:\s+(?:-C\s+\S+|-c\s+\S+|--no-pager))*\s+"

BLOCKED_COMMANDS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(GIT_PREFIX + r"(?:commit|push)\b[^\n]*--no-verify\b", re.I),
        "Do not bypass Git hooks with --no-verify.",
    ),
    (
        re.compile(r"\bcore\.hooksPath(?:=|\s+)(?!\.githooks(?:\s|$|[;&|]))[^\s;&|]+", re.I),
        "core.hooksPath must stay .githooks (the pre-push hook runs just check).",
    ),
    (
        re.compile(r"--unset(?:-all)?\s+core\.hooksPath\b", re.I),
        "core.hooksPath must stay .githooks (the pre-push hook runs just check).",
    ),
    (
        re.compile(
            GIT_PREFIX + r"push\b[^\n]*(?:--force\b|(?:^|\s)-f(?:\s|$)|(?:^|\s)\+\S+)",
            re.I,
        ),
        "Force pushing requires manual execution.",
    ),
    (
        re.compile(GIT_PREFIX + r"reset\b[^\n]*--hard\b", re.I),
        "git reset --hard requires manual execution.",
    ),
    (
        re.compile(
            r"\brm\b(?=[^\n]*?(?:\s+-[^\s]*r|--recursive\b))"
            r"(?=[^\n]*?(?:\s+-[^\s]*f|--force\b))",
            re.I,
        ),
        "Recursive forced deletion requires manual execution.",
    ),
    (
        re.compile(
            r"\bRemove-Item\b(?=[^\n]*-Recurse\b)(?=[^\n]*-Force\b)",
            re.I,
        ),
        "Recursive forced deletion requires manual execution.",
    ),
    (
        re.compile(r"\b(?:pip\d*|python(?:3(?:\.\d+)?)?\s+-m\s+pip)\s+install\b", re.I),
        "Use uv add or uv sync instead of pip install.",
    ),
    (
        re.compile(r"\balembic\b[^\n]*\bdowngrade\b|\bjust\s+downgrade\b", re.I),
        "Database downgrades require manual execution.",
    ),
    (
        re.compile(r"\bDROP\s+(?:DATABASE|SCHEMA)\b", re.I),
        "Dropping databases or schemas requires manual execution.",
    ),
)

SECRET_SHELL_PATH = re.compile(r"(?<![\w.-])\.env(?!\.example\b)(?:\.[\w-]+)?\b", re.I)

PROTECTED_SHELL_PATH = re.compile(
    r"uv\.lock\b|"
    r"\.githooks[/\\]|\.git[/\\]|\.claude[/\\]hooks[/\\]|"
    r"\.claude[/\\]settings(?:\.local)?\.json\b",
    re.I,
)
SHELL_MUTATION = re.compile(
    # A redirect that writes (`>` or `>>`), but not a descriptor copy such as `2>&1`
    # nor a discard such as `2>/dev/null`.
    r"(?:>>?(?!\s*&)(?!\s*/dev/null\b)|\b(?:rm|mv|cp|tee|touch|truncate|chmod|chown|ln)\b|"
    r"\b(?:sed|perl)\b[^\n]*\s-i\b|"
    r"\bgit\b[^\n]*\b(?:checkout|restore|rm|mv)\b|"
    r"\b(?:Set-Content|Add-Content|Out-File|Remove-Item|Move-Item|Copy-Item)\b|"
    r"\b(?:write_text|write_bytes|WriteAllText|WriteAllBytes)\b|"
    r"\bopen\s*\([^)]*,\s*['\"][wax])",
    re.I,
)


def deny(reason: str) -> int:
    print(f"BLOCKED by Claude Code guard: {reason}", file=sys.stderr)
    return 2


def protected_path(path: Path) -> str | None:
    """Return a reason for direct writes to protected project files."""
    parts = tuple(part.lower() for part in path.parts)
    name = path.name.lower()

    if name == "uv.lock":
        return "uv.lock must be generated using uv."
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return "Environment files must be edited manually; use .env.example."
    if ".git" in parts[:-1]:
        return "Git internals must not be edited directly."
    if ".githooks" in parts[:-1]:
        return "The pre-push hook (just check) is edited by the author only."
    for index, part in enumerate(parts[:-1]):
        if part != ".claude":
            continue
        following = parts[index + 1 :]
        if following[0] == "hooks":
            return "Claude Code hooks are edited by the author only."
        if following in (("settings.json",), ("settings.local.json",)):
            return "Claude Code settings are edited by the author only."
    return None


def resolve(raw: str, cwd: Any) -> Path:
    base = Path(cwd) if isinstance(cwd, str) and cwd else PROJECT_ROOT
    target = Path(raw).expanduser()
    return (target if target.is_absolute() else base / target).resolve()


def check_edit(tool_input: dict[str, Any], cwd: Any) -> int:
    raw = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not isinstance(raw, str) or not raw:
        return 0

    path = resolve(raw, cwd)
    relative = path.relative_to(PROJECT_ROOT) if path.is_relative_to(PROJECT_ROOT) else path
    reason = protected_path(relative)
    return deny(reason) if reason else 0


def check_command(command: str) -> int:
    for pattern, reason in BLOCKED_COMMANDS:
        if pattern.search(command):
            return deny(reason)

    if SECRET_SHELL_PATH.search(command):
        return deny("Environment files hold secrets; do not read or write them from the shell.")

    if PROTECTED_SHELL_PATH.search(command) and SHELL_MUTATION.search(command):
        return deny(
            "This command may modify a protected file (uv.lock, Git internals, "
            ".githooks, Claude Code hooks or settings); run it manually."
        )

    return 0


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return deny("Unreadable hook payload.")

    if not isinstance(event, dict):
        return deny("Unreadable hook payload.")

    tool_name = event.get("tool_name")
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0

    if tool_name in SHELL_TOOLS:
        return check_command(str(tool_input.get("command") or ""))

    if tool_name in EDIT_TOOLS:
        return check_edit(tool_input, event.get("cwd"))

    return 0


if __name__ == "__main__":
    sys.exit(main())
