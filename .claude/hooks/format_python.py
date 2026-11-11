"""PostToolUse hook: fix and check every Python file right after Claude writes it.

Runs `ruff check --fix` (imports included) and `ruff format` on that file only. If
ruff still finds something it cannot fix, it exits with code 2 so Claude gets the
errors at once and fixes them before going on. Silent when everything is clean.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
RUFF = ("uv", "run", "--no-sync", "--quiet", "ruff")


def ruff(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*RUFF, *arguments], cwd=ROOT, capture_output=True, text=True, check=False
    )


def main() -> int:
    event = json.load(sys.stdin)
    path = Path(str(event.get("tool_input", {}).get("file_path", "")))
    if path.suffix != ".py" or not path.is_file() or not path.resolve().is_relative_to(ROOT):
        return 0

    ruff("check", "--fix", "--quiet", str(path))
    ruff("format", "--quiet", str(path))
    remaining = ruff("check", "--output-format=concise", str(path))
    if remaining.returncode == 0:
        return 0

    print(
        f"ruff found problems it cannot fix in {path.relative_to(ROOT)}:\n"
        f"{remaining.stdout}{remaining.stderr}",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
