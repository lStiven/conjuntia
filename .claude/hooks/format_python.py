"""Format changed Python files with Ruff after Claude edits them.

F401 (unused imports) is deferred to the Stop hook so intermediate edits
can contain imports that later edits will use.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2]).resolve()
RUFF = ("uv", "run", "--no-sync", "--quiet", "ruff")


def ruff(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*RUFF, *arguments], cwd=ROOT, capture_output=True, text=True, check=False
    )


def main() -> int:
    event = json.load(sys.stdin)
    raw = event.get("tool_input", {}).get("file_path")
    if not isinstance(raw, str) or not raw:
        return 0

    path = Path(raw).resolve()
    if path.suffix != ".py" or not path.is_file() or not path.is_relative_to(ROOT):
        return 0

    # A nonzero result here can be F401, intentionally deferred until Stop.
    ruff("check", "--fix", "--unfixable", "F401", "--quiet", str(path))

    formatted = ruff("format", "--quiet", str(path))
    if formatted.returncode != 0:
        print(
            f"ruff format failed for {path.relative_to(ROOT)}:\n"
            f"{formatted.stdout}{formatted.stderr}",
            file=sys.stderr,
        )
        return 2

    remaining = ruff("check", "--output-format=concise", "--ignore", "F401", str(path))
    if remaining.returncode != 0:
        print(
            f"ruff check failed for {path.relative_to(ROOT)}:\n"
            f"{remaining.stdout}{remaining.stderr}",
            file=sys.stderr,
        )
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())
