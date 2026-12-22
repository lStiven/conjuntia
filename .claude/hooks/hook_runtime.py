"""Resource limits shared by the Stop hooks (verify.py, verify_web.py).

The Stop hooks used to start the whole backend suite, a full vitest run (one jsdom worker
per core) and the type checkers at the same time, in every open session, and a timeout
only killed the direct child, so pytest and vitest workers kept running orphaned. That
exhausted memory and CPU. Here:

- One heavy hook at a time on the machine (`heavy_slot`): the backend and frontend Stop
  hooks of every session take turns; a hook that cannot get the slot in time skips its
  checks with a warning instead of piling up.
- Every child runs in its own process group with low CPU priority, and the whole group
  is killed on timeout or when Claude Code ends the hook (SIGTERM, SIGINT, SIGHUP).
- One time budget for the whole hook, below its timeout in `.claude/settings.json`, so
  the hook always ends by itself and cleans up.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from types import FrameType
from typing import IO

STATE_DIR = Path(tempfile.gettempdir()) / "mi-conjunto-claude-hooks"
HEAVY_LOCK = STATE_DIR / "heavy.lock"
# The same file scripts/test-lock.sh holds: one test run at a time on the machine.
TEST_LOCK = Path(os.environ.get("TMPDIR") or "/tmp") / "mi_conjunto_tests.lock"

# The hooks' timeout in .claude/settings.json is 900 s: finish well before it.
BUDGET_SECONDS = 600
SLOT_WAIT_SECONDS = 120
NICE = ("nice", "-n", "15")

_STARTED = time.monotonic()
_children: set[subprocess.Popen[str]] = set()


def remaining() -> float:
    return BUDGET_SECONDS - (time.monotonic() - _STARTED)


def _group_alive(group: int) -> bool:
    try:
        os.killpg(group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _kill_group(process: subprocess.Popen[str]) -> None:
    """Stop the whole group: the leader's exit does not mean its children ended, so whatever
    outlives SIGTERM gets SIGKILL either way."""
    group = process.pid  # start_new_session: the leader's pid is the group's id
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(group, signal.SIGTERM)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=5)
    # A moment for the children to finish; an ended child nobody has reaped still counts, so
    # this is short.
    deadline = time.monotonic() + 1
    while _group_alive(group) and time.monotonic() < deadline:
        time.sleep(0.05)
    if _group_alive(group):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(group, signal.SIGKILL)
    process.wait()


def _on_signal(signum: int, _frame: FrameType | None) -> None:
    for process in list(_children):
        _kill_group(process)
    sys.exit(128 + signum)


for _signal in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
    signal.signal(_signal, _on_signal)


def run(command: Sequence[str], cwd: Path, env: dict[str, str] | None = None) -> tuple[int, str]:
    """Run a command niced, in its own process group, within the remaining budget."""
    timeout = remaining()
    if timeout <= 5:
        return 124, f"Skipped, the hook's time budget ({BUDGET_SECONDS} s) is spent."
    try:
        process = subprocess.Popen(
            [*NICE, *command],
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
            env={**os.environ, **(env or {})},
        )
    except OSError as error:
        return 127, f"Could not run {command[0]}: {error}"
    _children.add(process)
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_group(process)
        return 124, f"Timed out after {int(timeout)} s and was stopped: {' '.join(command)}"
    finally:
        _children.discard(process)
    return process.returncode, (output or "").strip()


def _try_lock(handle: IO[str], wait: float) -> bool:
    deadline = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(2)


@contextlib.contextmanager
def heavy_slot(wait: float = SLOT_WAIT_SECONDS) -> Iterator[bool]:
    """Yield True holding the machine-wide slot for heavy checks, or False if busy."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with HEAVY_LOCK.open("a", encoding="utf-8") as handle:
        acquired = _try_lock(handle, min(wait, max(remaining() - 30, 0)))
        try:
            yield acquired
        finally:
            if acquired:
                fcntl.flock(handle, fcntl.LOCK_UN)


@contextlib.contextmanager
def test_lock() -> Iterator[bool]:
    """Yield True holding scripts/test-lock.sh's lock (never waits), or False if busy."""
    with TEST_LOCK.open("a", encoding="utf-8") as handle:
        acquired = _try_lock(handle, 0)
        info = Path(f"{TEST_LOCK}.info")
        if acquired:
            with contextlib.suppress(OSError):
                info.write_text(
                    f"pid:     {os.getpid()}\ncommand: Claude Code Stop hook (verify.py)\n",
                    encoding="utf-8",
                )
        try:
            yield acquired
        finally:
            if acquired:
                with contextlib.suppress(OSError):
                    info.unlink()
                fcntl.flock(handle, fcntl.LOCK_UN)
