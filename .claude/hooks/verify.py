"""Incremental, read-only verification for Claude Code sessions.

SessionStart records the initial source fingerprint and checks environment readiness.
Stop validates modified Python files and relevant tests, without rewriting source.
A successful partial check never replaces the final `just check` requirement.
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

WATCHED_DIRS = (
    "src",
    "tests",
    "migrations",
    "scripts",
    ".claude/hooks",
)

WATCHED_FILES = (
    "pyproject.toml",
    "uv.lock",
    "alembic.ini",
)

BROAD_FILES = frozenset(WATCHED_FILES)

STATE_DIR = Path(tempfile.gettempdir()) / "mi-conjunto-claude-hooks"

UV = ("uv", "run", "--no-sync", "--quiet")

PYTEST = (
    *UV,
    "pytest",
    "-q",
    "--no-header",
    "--tb=short",
    "-W",
    "error::DeprecationWarning",
)

MAX_BLOCKS = 3
STEP_TIMEOUT = 300
TAIL_LINES = 60


def state_file(event: dict[str, Any]) -> Path:
    session = re.sub(
        r"[^A-Za-z0-9_-]",
        "_",
        str(event.get("session_id") or "default"),
    )
    return STATE_DIR / f"{session}.json"


def load(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    return data if isinstance(data, dict) else None


def save(
    path: Path,
    files: dict[str, str],
    blocks: int = 0,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(
            {
                "files": files,
                "blocks": blocks,
            }
        ),
        encoding="utf-8",
    )

    temporary.replace(path)


def fingerprint() -> dict[str, str]:
    paths = [ROOT / name for name in WATCHED_FILES]

    for directory in WATCHED_DIRS:
        paths.extend((ROOT / directory).rglob("*.py"))

    return {
        path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
        if path.is_file() and "__pycache__" not in path.parts
    }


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
        or path.startswith(
            (
                "src/mi_conjunto/shared/",
                "migrations/",
            )
        )
        or (path.startswith("src/mi_conjunto/") and path.count("/") == 2)
        or (path.startswith("tests/") and path.count("/") == 1)
    )


def run(command: Sequence[str]) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=STEP_TIMEOUT,
            check=False,
        )

    except subprocess.TimeoutExpired:
        return 1, f"Timed out after {STEP_TIMEOUT} seconds."

    except OSError as error:
        return 1, str(error)

    return (
        completed.returncode,
        (completed.stdout + completed.stderr).strip(),
    )


def failure(
    name: str,
    command: Sequence[str],
    output: str,
) -> str:
    lines = output.splitlines()

    tail = "\n".join(lines[-TAIL_LINES:])

    prefix = f"(last {TAIL_LINES} of {len(lines)} lines)\n" if len(lines) > TAIL_LINES else ""

    return f"## {name} failed: `{' '.join(command)}`\n{prefix}{tail}"


def coverage_threshold() -> int:
    source = (ROOT / "scripts" / "module_coverage.py").read_text(encoding="utf-8")

    match = re.search(
        r"^THRESHOLD\s*=\s*(\d+)",
        source,
        re.MULTILINE,
    )

    if match is None:
        raise ValueError("Missing THRESHOLD in scripts/module_coverage.py")

    return int(match.group(1))


def verify(
    changed: Iterable[str],
) -> tuple[list[str], list[str], list[str]]:
    """Return blocking failures, non-blocking coverage warnings, and checks run."""

    paths = sorted(set(changed))

    failures: list[str] = []
    warnings: list[str] = []
    checks: list[str] = []

    python_files = [path for path in paths if path.endswith(".py") and (ROOT / path).is_file()]

    # Ruff: validation only, never modify source during Stop.
    if python_files:
        for name, command in (
            (
                "ruff check",
                (
                    *UV,
                    "ruff",
                    "check",
                    "--output-format=concise",
                    *python_files,
                ),
            ),
            (
                "ruff format",
                (
                    *UV,
                    "ruff",
                    "format",
                    "--check",
                    *python_files,
                ),
            ),
        ):
            code, output = run(command)

            if code != 0:
                failures.append(failure(name, command, output))

        checks.append("ruff")

    # Type checking is required for production source changes.
    if any(path.startswith("src/") or path in BROAD_FILES for path in paths):
        command = (
            *UV,
            "mypy",
            "--strict",
            "src",
        )

        code, output = run(command)

        if code != 0:
            failures.append(
                failure(
                    "mypy --strict",
                    command,
                    output,
                )
            )

        checks.append("mypy")

    # Skip pytest when only unrelated files changed.
    if not any(
        path.startswith(
            (
                "src/",
                "tests/",
                "migrations/",
            )
        )
        or path in BROAD_FILES
        for path in paths
    ):
        return failures, warnings, checks

    broad = any(is_broad(path) for path in paths)

    modules = sorted({module for path in paths if (module := module_of(path))})

    # Production modules must have corresponding test directories.
    missing = [
        module
        for module in modules
        if any(path.startswith(f"src/mi_conjunto/{module}/") for path in paths)
        and not (ROOT / "tests" / module).is_dir()
    ]

    if missing:
        failures.append("Missing test directories for changed modules: " + ", ".join(missing))

    # Broad changes require the complete test suite.
    if broad:
        targets = ["tests"]

    else:
        targets = [f"tests/{module}" for module in modules if (ROOT / "tests" / module).is_dir()]

        targets.extend(
            path
            for path in (
                "tests/test_architecture.py",
                "tests/test_app.py",
            )
            if (ROOT / path).is_file()
        )

    if not targets:
        failures.append("No test targets were found for the changed Python files.")
        return failures, warnings, checks

    # Execute the affected tests and collect coverage.
    command = (
        *PYTEST,
        "--cov",
        "--cov-report=",
        *targets,
    )

    code, output = run(command)

    checks.append("pytest")

    if code != 0:
        failures.append(
            failure(
                "pytest",
                command,
                output,
            )
        )

        return failures, warnings, checks

    if not modules:
        return failures, warnings, checks

    try:
        threshold = coverage_threshold()

    except (OSError, ValueError) as error:
        failures.append(f"Coverage threshold cannot be determined: {error}")

        return failures, warnings, checks

    # Check coverage per affected module.
    for module in modules:
        base = f"src/mi_conjunto/{module}"

        report = (
            *UV,
            "coverage",
            "report",
            f"--include={base}/*,{base}/**/*",
            f"--fail-under={threshold}",
        )

        code, output = run(report)

        if code != 0:
            total = next(
                (line for line in output.splitlines() if line.startswith("TOTAL")),
                "",
            )

            measured = total.split()[-1] if total else "unknown (see coverage report)"

            warnings.append(f"{module} coverage not verified at >= {threshold}%: {measured}")

    checks.append("coverage")

    return failures, warnings, checks


def start(event: dict[str, Any]) -> int:
    path = state_file(event)

    if load(path) is None:
        save(path, fingerprint())

    notes: list[str] = []

    code, hooks_path = run(
        (
            "git",
            "config",
            "core.hooksPath",
        )
    )

    if code != 0 or hooks_path != ".githooks":
        notes.append("Git pre-push hook unavailable: run `just setup`.")

    code, _ = run(
        (
            "uv",
            "sync",
            "--locked",
            "--check",
        )
    )

    if code != 0:
        notes.append("Local environment differs from uv.lock: run `just setup`.")

    if notes:
        print("\n".join(notes))

    return 0


def stop(event: dict[str, Any]) -> int:
    path = state_file(event)

    state = load(path)

    if state is None:
        save(path, fingerprint())
        return 0

    before = state.get("files", {})

    if not isinstance(before, dict):
        save(path, fingerprint())
        return 0

    current = fingerprint()

    changed = {
        path for path in before.keys() | current.keys() if before.get(path) != current.get(path)
    }

    if not changed:
        return 0

    failures, warnings, checks = verify(changed)

    # Blocking verification failures.
    if failures:
        attempts = int(state.get("blocks", 0)) + 1

        if attempts > MAX_BLOCKS:
            save(
                path,
                before,
                blocks=MAX_BLOCKS,
            )

            print(
                json.dumps(
                    {
                        "systemMessage": (
                            "Automatic verification still FAILS "
                            "after 3 retries. "
                            "Do not mark the work complete; "
                            "run `just check` and resolve the errors. " + " ".join(failures)[:500]
                        )
                    }
                )
            )

            return 0

        save(
            path,
            before,
            blocks=attempts,
        )

        print(
            json.dumps(
                {
                    "decision": "block",
                    "reason": (
                        "Changed-file checks failed. "
                        "Fix the actual error, "
                        "do not relax quality rules.\n\n" + "\n\n".join(failures)
                    ),
                }
            )
        )

        return 0

    # Coverage warnings must not mark the task as complete.
    if warnings:
        save(path, before)

        print(
            json.dumps(
                {
                    "systemMessage": (
                        f"Incremental checks passed "
                        f"({', '.join(checks)}), "
                        "but coverage is below threshold "
                        "or unverified: " + "; ".join(warnings) + ". Work is NOT done; "
                        "`just check` remains mandatory."
                    )
                }
            )
        )

        return 0

    # Advance the fingerprint only after successful verification.
    save(path, current)

    print(
        json.dumps(
            {
                "systemMessage": (
                    f"Incremental checks passed for "
                    f"{len(changed)} changed file(s): "
                    f"{', '.join(checks) or 'no checks required'}. "
                    "Final `just check` and CI are still "
                    "required before completion."
                )
            }
        )
    )

    return 0


def main(arguments: list[str]) -> int:
    event = json.load(sys.stdin) if not sys.stdin.isatty() else {}

    if arguments == ["start"]:
        return start(event)

    if arguments == ["stop"]:
        return stop(event)

    print(
        "Usage: verify.py start|stop",
        file=sys.stderr,
    )

    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
