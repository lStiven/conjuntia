"""Verify what Claude changed before it hands control back to the user.

`start` (SessionStart) saves a fingerprint of every watched file and warns Claude
if the environment is not set up. `stop` (Stop) compares the files against that
fingerprint and, only for what changed, runs the checks the justfile declares:

1. ruff on the changed files (what it can fix is fixed silently),
2. `mypy --strict src` if anything under src/ or the dependencies changed,
3. pytest with per-module coverage for the affected modules, plus the
   architecture and app tests.

A failure in 1-3 blocks the stop and hands Claude the tail of the output, up to
MAX_BLOCKS times in a row. Coverage below the threshold is only reported to the
user: it does not block, because a task can stop half-way to ask something.
When everything passes, the fingerprint moves forward. With no changes, nothing
runs. Changes made through Bash or by subagents are caught as well.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
PACKAGE = ROOT / "src" / "mi_conjunto"
WATCHED_DIRS = ("src", "tests", "migrations", "scripts", ".claude/hooks")
WATCHED_FILES = ("pyproject.toml", "uv.lock", "alembic.ini")
# A change in one of these can break any module, so every test runs. So does a change
# in the composition root (src/mi_conjunto/*.py), shared and the migrations.
BROAD_FILES = frozenset({"pyproject.toml", "uv.lock", "alembic.ini"})
STATE_DIR = Path(tempfile.gettempdir()) / "mi-conjunto-claude-hooks"
UV = ("uv", "run", "--no-sync", "--quiet")
PYTEST = (*UV, "pytest", "-q", "--no-header", "--tb=short", "-W", "error::DeprecationWarning")
NO_TESTS_COLLECTED = 5
MAX_BLOCKS = 3
TAIL_LINES = 60
STEP_TIMEOUT = 300


# --- state -----------------------------------------------------------------------------


def state_file(event: dict[str, Any]) -> Path:
    session = re.sub(r"[^A-Za-z0-9_-]", "_", str(event.get("session_id") or "default"))
    return STATE_DIR / f"{session}.json"


def load(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def save(path: Path, files: dict[str, str], blocks: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"files": files, "blocks": blocks}), encoding="utf-8")


def fingerprint() -> dict[str, str]:
    paths = [ROOT / name for name in WATCHED_FILES]
    for directory in WATCHED_DIRS:
        paths.extend((ROOT / directory).rglob("*.py"))
    return {
        path.relative_to(ROOT).as_posix(): hashlib.sha1(path.read_bytes()).hexdigest()
        for path in paths
        if path.is_file() and "__pycache__" not in path.parts
    }


# --- what to check ---------------------------------------------------------------------


def coverage_threshold() -> int:
    """Read from scripts/module_coverage.py so there is a single source of truth."""
    source = (ROOT / "scripts" / "module_coverage.py").read_text(encoding="utf-8")
    match = re.search(r"^THRESHOLD = (\d+)", source, re.MULTILINE)
    return int(match.group(1)) if match else 90


def module_of(path: str) -> str | None:
    parts = path.split("/")
    if path.startswith("src/mi_conjunto/") and len(parts) > 3:
        name = parts[2]
    elif path.startswith("tests/") and len(parts) > 2:
        name = parts[1]
    else:
        return None
    return name if (PACKAGE / name / "__init__.py").is_file() else None


def is_broad(path: str) -> bool:
    return (
        path in BROAD_FILES
        or path.startswith(("src/mi_conjunto/shared/", "migrations/"))
        or (path.startswith("src/mi_conjunto/") and path.count("/") == 2)  # composition root
        or (path.startswith("tests/") and path.count("/") == 1)  # conftest, root tests
    )


def run(command: Sequence[str]) -> tuple[int, str]:
    try:
        done = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=STEP_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 1, f"Timed out after {STEP_TIMEOUT} s."
    except OSError as error:
        return 1, str(error)
    return done.returncode, (done.stdout + done.stderr).strip()


def failure(name: str, command: Sequence[str], output: str) -> str:
    lines = output.splitlines()
    shown = "\n".join(lines[-TAIL_LINES:])
    cut = f"(last {TAIL_LINES} of {len(lines)} lines)\n" if len(lines) > TAIL_LINES else ""
    return f"## {name} failed: `{' '.join(command)}`\n{cut}{shown}"


def verify(changed: Iterable[str]) -> tuple[list[str], list[str], list[str]]:
    """Returns (failures, coverage warnings, names of the checks that ran)."""
    changed = sorted(changed)
    failures: list[str] = []
    warnings: list[str] = []
    ran: list[str] = []

    python_files = [p for p in changed if p.endswith(".py") and (ROOT / p).is_file()]
    if python_files:
        run((*UV, "ruff", "check", "--fix", "--quiet", *python_files))
        run((*UV, "ruff", "format", "--quiet", *python_files))
        for name, command in (
            ("ruff check", (*UV, "ruff", "check", "--output-format=concise", *python_files)),
            ("ruff format", (*UV, "ruff", "format", "--check", *python_files)),
        ):
            code, output = run(command)
            if code != 0:
                failures.append(failure(name, command, output))
        ran.append("ruff")

    if any(p.startswith("src/") or p in BROAD_FILES for p in changed):
        command = (*UV, "mypy", "--strict", "src")
        code, output = run(command)
        if code != 0:
            failures.append(failure("mypy --strict", command, output))
        ran.append("mypy")

    if not any(
        p.startswith(("src/", "tests/", "migrations/")) or p in BROAD_FILES for p in changed
    ):
        return failures, warnings, ran

    broad = any(is_broad(p) for p in changed)
    modules = sorted({m for p in changed if (m := module_of(p))})
    if broad:
        targets = ["tests"]
    else:
        targets = [f"tests/{m}" for m in modules if (ROOT / "tests" / m).is_dir()]
        targets += ["tests/test_architecture.py", "tests/test_app.py"]

    # The modules' own tests run with coverage, exactly like `just coverage <module>`.
    covered = [t for t in targets if t == "tests" or (ROOT / t).is_dir()]
    plain = [t for t in targets if t not in covered]
    tests_ok = True
    for paths, extra in ((covered, ("--cov", "--cov-report=")), (plain, ())):
        if not paths:
            continue
        command = (*PYTEST, *extra, *paths)
        code, output = run(command)
        if code not in (0, NO_TESTS_COLLECTED):
            failures.append(failure("pytest", command, output))
            tests_ok = False
    ran.append("tests")

    if tests_ok and covered and modules:
        threshold = coverage_threshold()
        for module in modules:
            base = f"src/mi_conjunto/{module}"
            code, output = run(
                (
                    *UV,
                    "coverage",
                    "report",
                    f"--include={base}/*,{base}/**/*",
                    f"--fail-under={threshold}",
                )
            )
            if code != 0:
                total = next((ln for ln in output.splitlines() if ln.startswith("TOTAL")), "")
                measured = total.split()[-1] if total else "no data"
                warnings.append(f"{module} below {threshold} % ({measured})")
        ran.append("coverage")

    return failures, warnings, ran


# --- entry points ----------------------------------------------------------------------


def start(event: dict[str, Any]) -> int:
    path = state_file(event)
    if load(path) is None:  # on resume or compaction the pending changes are kept
        save(path, fingerprint())

    notes: list[str] = []
    _, hooks_path = run(("git", "config", "core.hooksPath"))
    if hooks_path != ".githooks":
        notes.append("The git pre-push hook is not enabled: tell the user to run `just setup`.")
    code, _ = run(("uv", "sync", "--locked", "--check"))
    if code != 0:
        notes.append("The environment does not match uv.lock: tell the user to run `just setup`.")
    if notes:
        print("\n".join(notes))  # SessionStart stdout is added to Claude's context
    return 0


def stop(event: dict[str, Any]) -> int:
    path = state_file(event)
    state = load(path)
    if state is None:
        save(path, fingerprint())
        return 0

    before: dict[str, str] = state.get("files", {})
    now = fingerprint()
    changed = {p for p in before.keys() | now.keys() if before.get(p) != now.get(p)}
    if not changed:
        return 0

    failures, warnings, ran = verify(changed)

    if failures:
        blocks = int(state.get("blocks", 0)) + 1
        if blocks > MAX_BLOCKS:
            save(path, before)
            message = (
                f"Automatic verification still fails after {MAX_BLOCKS} attempts; "
                "Claude stopped anyway. Run `just check` to see the problems."
            )
            print(json.dumps({"systemMessage": message}))
            return 0
        save(path, before, blocks)
        reason = (
            "Automatic verification of the files changed in this session failed. "
            "Fix the cause (never by relaxing a check) before finishing.\n\n"
            + "\n\n".join(failures)
        )
        print(json.dumps({"decision": "block", "reason": reason}))
        return 0

    save(path, fingerprint())  # ruff may have rewritten files
    message = f"Verified {len(changed)} changed file(s): {', '.join(ran) or 'nothing to run'} OK."
    if warnings:
        message += " Coverage: " + "; ".join(warnings) + ". `just check` will fail until fixed."
    print(json.dumps({"systemMessage": message}))
    return 0


def main(arguments: list[str]) -> int:
    event = json.load(sys.stdin) if not sys.stdin.isatty() else {}
    if arguments == ["start"]:
        return start(event)
    if arguments == ["stop"]:
        return stop(event)
    print("Usage: verify.py start|stop", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
