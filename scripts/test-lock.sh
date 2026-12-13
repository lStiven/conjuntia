#!/usr/bin/env bash
# One test run at a time per machine, across every Claude session and worktree.
#
#   scripts/test-lock.sh status          says whether a run holds the lock, and who
#   scripts/test-lock.sh run <command>   waits for the lock, then runs the command holding it
#
# The tests recreate and truncate `<POSTGRES_DB>_test` and write the shared `.coverage` file, so two
# runs at once wipe each other's data and fail at random. The operating system releases the lock
# when the holder dies, so a crashed run never leaves it stuck. TEST_LOCK_WAIT_SECONDS (default
# 1800) bounds the wait; after it the command is not run and the exit code is 75.
set -euo pipefail

LOCK="${TMPDIR:-/tmp}/mi_conjunto_tests.lock"
INFO="$LOCK.info"
WAIT_SECONDS="${TEST_LOCK_WAIT_SECONDS:-1800}"

show_holder() {
    if [[ -s "$INFO" ]]; then
        sed 's/^/    /' "$INFO" >&2
    else
        echo "    (the holder has not written its details yet)" >&2
    fi
}

exec 9>>"$LOCK"

case "${1:-}" in
status)
    if flock -n 9; then
        echo "free: no test run holds the lock"
    else
        echo "BUSY: another session is running tests; do not start yours, wait or do other work" >&2
        show_holder
        exit 1
    fi
    ;;
run)
    shift
    [[ $# -gt 0 ]] || { echo "usage: $0 run <command...>" >&2; exit 2; }
    if ! flock -n 9; then
        echo "Another test run holds the lock; waiting for it to end:" >&2
        show_holder
        waited=0
        until flock -w 15 9; do
            waited=$((waited + 15))
            if ((waited >= WAIT_SECONDS)); then
                echo "Gave up after ${waited}s: the lock is still held. Not running: $*" >&2
                exit 75
            fi
            echo "  ...still waiting (${waited}s)" >&2
        done
    fi
    {
        echo "pid:     $$"
        echo "started: $(date -u +%H:%M:%SZ)"
        echo "cwd:     $PWD"
        echo "branch:  $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo '?')"
        echo "command: $*"
    } >"$INFO"
    trap 'rm -f "$INFO"' EXIT
    # The child must not inherit the lock: a process it leaves behind would hold it forever.
    "$@" 9>&-
    ;;
*)
    echo "usage: $0 status | run <command...>" >&2
    exit 2
    ;;
esac
