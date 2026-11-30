#!/usr/bin/env python3
"""Apply Prettier and safe oxlint fixes after Claude edits a frontend file in web/.

The frontend counterpart of format_python.py. It only touches the edited file, never
blocks when the frontend is not installed yet (no web/node_modules), and reports back
when it rewrote the file so the next edit starts from the new content.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

WEB = "web"
FORMATTED = frozenset({".ts", ".tsx", ".js", ".mjs", ".json", ".css", ".html", ".md", ".yaml"})
LINTED = frozenset({".ts", ".tsx", ".js", ".mjs"})
# Generated from openapi.json and src/routes; never edited, so never formatted here.
GENERATED = ("web/src/api/generated/", "web/src/routeTree.gen.ts")
EXCLUDED_DIRS = frozenset({"node_modules", "dist", "coverage"})
COMMAND_TIMEOUT_SECONDS = 60


def resolve_file(payload: dict[str, Any], root: Path) -> Path | None:
    """Return the edited frontend file inside web/, if eligible."""
    if payload.get("tool_name") not in {"Edit", "Write"}:
        return None

    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None

    raw = tool_input.get("file_path")
    if not isinstance(raw, str) or not raw:
        return None

    cwd = payload.get("cwd")
    base = Path(cwd) if isinstance(cwd, str) and cwd else root
    target = Path(raw).expanduser()
    path = (target if target.is_absolute() else base / target).resolve()

    if not path.is_file() or path.suffix not in FORMATTED:
        return None
    if not path.is_relative_to(root / WEB):
        return None

    relative = path.relative_to(root).as_posix()
    if relative.startswith(GENERATED) or EXCLUDED_DIRS.intersection(path.parts):
        return None
    if path.name == "pnpm-lock.yaml":
        return None

    return path


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_pnpm(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["pnpm", "--dir", WEB, "exec", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        timeout=COMMAND_TIMEOUT_SECONDS,
    )


def show_error(tool: str, path: Path, result: subprocess.CompletedProcess[str]) -> None:
    details = (result.stdout + "\n" + result.stderr).strip()
    print(
        f"{tool} failed for {path.name} (exit {result.returncode}).\n"
        f"{details[:3500]}\nFix the errors before finishing the task.",
        file=sys.stderr,
    )


def format_file(root: Path, path: Path) -> int:
    before = file_digest(path)
    relative_to_web = path.relative_to(root / WEB).as_posix()

    if path.suffix in LINTED:
        # Safe fixes only, without type information (the config leaves it off): fast,
        # and `pnpm lint` (Stop hook, `just web-check`) adds --type-aware over the project.
        fixed = run_pnpm(root, "oxlint", "--fix", relative_to_web)
        if fixed.returncode not in (0, 1):
            show_error("oxlint --fix", path, fixed)
            return 2

    formatted = run_pnpm(root, "prettier", "--write", "--log-level", "warn", relative_to_web)
    if formatted.returncode != 0:
        show_error("Prettier", path, formatted)
        return 2

    if path.suffix in LINTED:
        remaining = run_pnpm(root, "oxlint", relative_to_web)
        if remaining.returncode != 0:
            show_error("oxlint", path, remaining)
            return 2

    if file_digest(path) != before:
        relative = path.relative_to(root).as_posix()
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PostToolUse",
                        "additionalContext": (
                            f"Prettier/oxlint rewrote {relative} (formatting and safe fixes). "
                            "Re-read it before the next edit of that file."
                        ),
                    }
                }
            )
        )

    return 0


def main() -> int:
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
    root = root.resolve()

    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0

    if not isinstance(payload, dict):
        return 0

    path = resolve_file(payload, root)
    if path is None:
        return 0

    if not (root / WEB / "node_modules").is_dir():
        print(
            f"Frontend not installed, {path.name} was not formatted: run `just web-setup`.",
            file=sys.stderr,
        )
        return 0

    try:
        return format_file(root, path)
    except subprocess.TimeoutExpired:
        print(
            f"Formatting timed out after {COMMAND_TIMEOUT_SECONDS} s on {path.name}; "
            "run `just web-format` before finishing.",
            file=sys.stderr,
        )
        return 2
    except OSError as error:
        print(f"pnpm could not run on {path.name}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
