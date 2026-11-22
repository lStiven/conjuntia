#!/usr/bin/env python3
"""Apply safe Ruff fixes and formatting after Claude edits Python files."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

EXCLUDED_DIRS = frozenset({".claude", ".git", ".githooks", ".venv", "venv", "__pycache__"})
RUFF_COMMAND = ("uv", "run", "--no-sync", "--quiet", "ruff")
COMMAND_TIMEOUT_SECONDS = 20


def resolve_file(payload: dict[str, Any], root: Path) -> Path | None:
    """Return an edited Python file inside the repository, if eligible."""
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

    if not path.is_file() or path.suffix != ".py":
        return None

    if not path.is_relative_to(root):
        return None

    if EXCLUDED_DIRS.intersection(path.relative_to(root).parts):
        return None

    return path


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_ruff(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*RUFF_COMMAND, *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        timeout=COMMAND_TIMEOUT_SECONDS,
    )


def show_error(stage: str, path: Path, result: subprocess.CompletedProcess[str]) -> None:
    details = (result.stdout + "\n" + result.stderr).strip()
    print(
        f"Ruff {stage} failed for {path.name} (exit {result.returncode}).\n"
        f"{details[:3500]}\nFix the errors before finishing the task.",
        file=sys.stderr,
    )


def format_file(root: Path, path: Path) -> int:
    """Auto-fix safely, format, then verify intermediate lint rules."""
    before = file_digest(path)

    # F401 is deferred until the final quality gate, so imports needed by
    # subsequent edits are not removed during intermediate implementation.
    lint_flags = ("--extend-ignore", "F401", "--no-unsafe-fixes")
    first_pass = run_ruff(root, "check", "--fix", *lint_flags, str(path))
    if first_pass.returncode not in (0, 1):
        show_error("autofix", path, first_pass)
        return 2

    formatted = run_ruff(root, "format", str(path))
    if formatted.returncode != 0:
        show_error("format", path, formatted)
        return 2

    remaining = run_ruff(root, "check", *lint_flags, "--output-format=concise", str(path))
    if remaining.returncode != 0:
        show_error("lint", path, remaining)
        return 2

    if file_digest(path) != before:
        relative = path.relative_to(root).as_posix()
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PostToolUse",
                        "additionalContext": (
                            f"Ruff rewrote {relative} (safe fixes and formatting). "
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

    try:
        return format_file(root, path)
    except subprocess.TimeoutExpired:
        print(
            f"Ruff timed out after {COMMAND_TIMEOUT_SECONDS} s on {path.name}; "
            "run `just format` before finishing.",
            file=sys.stderr,
        )
        return 2
    except OSError as error:
        print(f"Ruff could not run on {path.name}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
