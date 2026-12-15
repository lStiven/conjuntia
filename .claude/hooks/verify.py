"""Incremental, read-only verification of the backend for Claude Code sessions.

SessionStart records the initial source fingerprint and checks environment readiness.
Stop validates the Python files this session modified and the relevant tests, without
rewriting source. A file changed by someone else (another session, an editor, a
formatter, a branch switch) is not this session's work: it is not verified here.
A session that only touched web/ never runs backend checks; verify_web.py covers it.
A successful partial check never replaces the final gate (`just check-changed`).

Resources (see hook_runtime.py): the checks run niced, one heavy hook at a time on the
machine, inside a time budget, and the tests only when scripts/test-lock.sh's lock is
free. A broad change (shared, migrations, settings, dependencies) never runs the whole
suite here: that is `just check-changed`'s job.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import hook_runtime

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

STATE_DIR = hook_runtime.STATE_DIR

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
TAIL_LINES = 60

EDIT_TOOLS = frozenset({"Edit", "Write", "NotebookEdit"})
SHELL_TOOLS = frozenset({"Bash", "PowerShell"})

# Shell commands that write backend source themselves, so the files they touch cannot be
# listed from the transcript: after one, every backend difference is checked.
# Git commands (checkout, switch, stash, merge, pull, rebase...) are NOT here on purpose:
# they bring code that is already committed or that belongs to someone else, and they do
# not make this session the author of every difference in a shared checkout. The final
# gate before a push still covers everything that differs from master.
SHELL_WRITES_BACKEND = re.compile(
    r"\bjust\s+(?:migration|format)\b"
    r"|\balembic\s+revision\b"
    r"|\buv\s+(?:add|remove|sync|lock)\b"
    r"|\bruff\s+(?:format\b(?![^\n]*--(?:check|diff))|check\b[^\n]*--fix)",
    re.IGNORECASE,
)
# In-place editors count only when they may reach the backend: a command that names
# web/ paths and no backend path is the frontend's business.
SHELL_EDITS_IN_PLACE = re.compile(r"\b(?:sed|perl)\b[^\n]*\s-i\b", re.IGNORECASE)
BACKEND_PATH = re.compile(
    r"(?:^|[\s'\"=]|\./)(?:src|tests|migrations|scripts|\.claude/hooks)/"
    r"|\b(?:pyproject\.toml|uv\.lock|alembic\.ini)\b"
)
WEB_PATH = re.compile(r"(?:^|[\s'\"=/])web/")


def shell_may_change_backend(command: str) -> bool:
    if SHELL_WRITES_BACKEND.search(command):
        return True
    if SHELL_EDITS_IN_PLACE.search(command):
        only_web = WEB_PATH.search(command) is not None and BACKEND_PATH.search(command) is None
        return not only_web
    return False


class Activity(NamedTuple):
    """What the session did since the last verified Stop."""

    touched: frozenset[str]
    shell_may_change_source: bool
    total_lines: int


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
    offset: int = 0,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(
            {
                "files": files,
                "blocks": blocks,
                "offset": offset,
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


def relative_to_root(raw: str) -> str | None:
    """Return the project-relative POSIX path of a file the model wrote, if inside ROOT."""
    try:
        resolved = Path(raw).expanduser().resolve()
        return resolved.relative_to(ROOT.resolve()).as_posix()
    except (OSError, ValueError):
        return None


def session_activity(event: dict[str, Any], offset: int) -> Activity | None:
    """List the files this session wrote since transcript line `offset`.

    Returns None when the transcript is not available, so the caller falls back to
    checking every difference instead of silently skipping the verification. The
    transcript is streamed line by line: it can be very large in a long session.
    """
    raw = event.get("transcript_path")

    if not isinstance(raw, str) or not raw:
        return None

    touched: set[str] = set()
    shell = False
    total = 0

    try:
        with Path(raw).open(encoding="utf-8") as transcript:
            for total, line in enumerate(transcript, start=1):
                if total <= offset or '"tool_use"' not in line:
                    continue

                try:
                    entry = json.loads(line)
                except ValueError:
                    continue

                message = entry.get("message") if isinstance(entry, dict) else None
                content = message.get("content") if isinstance(message, dict) else None

                if not isinstance(content, list):
                    continue

                for block in content:
                    if not isinstance(block, dict) or block.get("type") != "tool_use":
                        continue

                    name = block.get("name")
                    arguments = block.get("input")

                    if not isinstance(arguments, dict):
                        continue

                    if name in EDIT_TOOLS:
                        target = arguments.get("file_path") or arguments.get("notebook_path")
                        relative = relative_to_root(target) if isinstance(target, str) else None

                        if relative is not None:
                            touched.add(relative)

                    elif name in SHELL_TOOLS and shell_may_change_backend(
                        str(arguments.get("command") or "")
                    ):
                        shell = True
    except OSError:
        return None

    # A shorter transcript than the saved offset means it was rewritten: start over.
    if offset > total:
        return session_activity(event, 0)

    return Activity(frozenset(touched), shell, total)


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
    return hook_runtime.run(command, ROOT)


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
    filter_mypy: bool = False,
) -> tuple[list[str], list[str], list[str]]:
    """Return blocking failures, non-blocking warnings, and checks run.

    With `filter_mypy`, `changed` is the session's own work: mypy checks the whole
    tree, so errors reported only in files outside `changed` belong to someone else
    and are reported as warnings, not as failures.
    """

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
            lines = output.splitlines()
            has_errors = any(": error:" in line for line in lines)
            own_errors = any(line.split(":", 1)[0] in paths for line in lines)

            if filter_mypy and has_errors and not own_errors:
                warnings.append(
                    "mypy --strict reports errors only in files this session did not "
                    "change (not blocking here, but the final gate will fail)"
                )

            else:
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

    # A broad change needs the whole suite: too heavy for a Stop hook.
    if any(is_broad(path) for path in paths):
        warnings.append(
            "tests NOT run here: the change is broad (shared, migrations, settings or "
            "dependencies) and needs the whole suite; run `just check-changed`"
        )
        return failures, warnings, checks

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

    # Execute the affected tests and collect coverage, never alongside another test run.
    command = (
        *PYTEST,
        "--cov",
        "--cov-report=",
        *targets,
    )

    with hook_runtime.test_lock() as locked:
        if not locked:
            warnings.append(
                "tests NOT run here: another test run holds the lock (`just test-status`)"
            )
            return failures, warnings, checks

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

    saved_offset = state.get("offset", 0)
    offset = saved_offset if isinstance(saved_offset, int) and saved_offset >= 0 else 0

    current = fingerprint()

    changed = {
        path for path in before.keys() | current.keys() if before.get(path) != current.get(path)
    }

    # Only what this session wrote is its own work. Without a readable transcript, or
    # after a shell command that may rewrite backend source, every difference is checked.
    activity = session_activity(event, offset)
    attributed = activity is not None and not activity.shell_may_change_source
    total = activity.total_lines if activity is not None else offset

    if attributed and activity is not None:
        changed &= activity.touched

        if not changed:
            # Whatever differs was changed by someone else: nothing to verify here.
            save(path, current, offset=total)
            return 0

    elif not changed:
        return 0

    with hook_runtime.heavy_slot() as slot:
        if not slot:
            print(
                json.dumps(
                    {
                        "systemMessage": (
                            "Backend checks NOT run: another session's checks are using the "
                            "machine. They run again at the next Stop; `just check-changed` "
                            "remains mandatory."
                        )
                    }
                )
            )
            return 0

        failures, warnings, checks = verify(changed, filter_mypy=attributed)

    # Blocking verification failures.
    if failures:
        attempts = int(state.get("blocks", 0)) + 1

        if attempts > MAX_BLOCKS:
            save(
                path,
                before,
                blocks=MAX_BLOCKS,
                offset=offset,
            )

            print(
                json.dumps(
                    {
                        "systemMessage": (
                            "Automatic verification still FAILS "
                            "after 3 retries. "
                            "Do not mark the work complete; "
                            "run `just api-check` and resolve the errors. "
                            + " ".join(failures)[:500]
                        )
                    }
                )
            )

            return 0

        save(
            path,
            before,
            blocks=attempts,
            offset=offset,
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

    # Warnings must not mark the task as complete.
    if warnings:
        save(path, before, offset=offset)

        print(
            json.dumps(
                {
                    "systemMessage": (
                        f"Incremental checks passed "
                        f"({', '.join(checks)}), "
                        "but with warnings: " + "; ".join(warnings) + ". Work is NOT done; "
                        "`just check-changed` remains mandatory."
                    )
                }
            )
        )

        return 0

    # Advance the fingerprint only after successful verification.
    save(path, current, offset=total)

    print(
        json.dumps(
            {
                "systemMessage": (
                    f"Incremental checks passed for "
                    f"{len(changed)} changed file(s): "
                    f"{', '.join(checks) or 'no checks required'}. "
                    "Final `just check-changed` and CI are still "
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
