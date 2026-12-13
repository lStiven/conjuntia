---
name: run-checks
description: Use in Mi Conjunto to run the project's checks (just check-changed, just api-check, just web-check, just check, just test <module>, a single pytest node, just types, just lint, just coverage) without flooding the conversation. Sends the full output to a scratch file and reports only what failed, with file:line and the likely cause. Never modifies code.
allowed-tools: Read, Grep, Glob, Bash(just:*), Bash(uv run pytest:*), Bash(ps:*), Bash(tail:*), Bash(grep:*), Bash(mktemp:*)
---

# Run the checks and report compactly

The point is to keep long output out of the conversation: run the command with its output redirected to a file, then read only the parts that matter. Never edit, create or delete project files, never change Git state, never install anything, and never retry with weaker settings (no `--no-verify`, no deselecting or skipping tests, no lowered thresholds).

## What to run

Run exactly what the user asks. If nothing specific, run `just check-changed`: it runs only the gates the branch needs, picked by `scripts/changed-areas.sh`. Useful forms:

- `just check-changed`: `just web-check` when only `web/` changed; both gates when the backend or `openapi.json` changed; nothing when only documentation changed. In the backend it needs no database: lint, types, pyright, audit, the architecture test and the unit tests of the modules `scripts/affected_modules.py` prints (changed ones and their dependents; all of them when it prints `all`). No integration test and no coverage: for those, run `just coverage <module>`; CI runs everything.
- `just api-check`: lint, `mypy --strict src`, pyright, per-module coverage (runs the whole backend test suite), pip-audit.
- `just web-check`: the frontend's format check, types, type-aware lint, tests with per-feature coverage, build and audit.
- `just check`: both gates, whatever changed.
- `just test <module>` or `uv run pytest -W error::DeprecationWarning <path>::<test>` for a narrower run.
- `just coverage <module>` for one module's tests and coverage.

Redirect the output into the session scratchpad (the path your harness gave you, or a `mktemp` file), for example `just check-changed > "$LOG" 2>&1; echo "exit=$?"`. Then read the failure lines with `grep -n -E "FAILED|ERROR|error:|Error|✗|below|Required"` and `tail -n 40 "$LOG"`, and open the file with Read around a failure only when needed.

Before running integration tests, check `ps` for another `pytest` already running in this container: sessions share the `_test` database and two runs wipe each other's data. If one is running, wait for it or report that instead of running.

`just check` and `just api-check` stop at the first failing recipe. When it fails before the tests, also run `just types` and `just coverage` so the report covers every step, and say that you did.

## Before blaming the code

If integration tests error with `failed to resolve host 'postgres'`, `connection refused` or a similar connection error, the database is not reachable: the tests need the dev container's Postgres. Report it as an environment problem, count how many tests it affected, and do not analyze those tests as code failures. Treat a missing `.venv` or an out-of-sync environment (`uv sync --locked --check`) the same way.

## Report

First line: the command(s) run and the overall result, e.g. `just check: FAILED at coverage (291 passed, 3 failed)`.

Then a table of the steps you ran (`lint`, `types`, `tests`, `coverage`, `audit`) with pass, fail or not run.

Then each failure, grouped when several share one cause:

- `tests/path/test_x.py::test_name` (or `src/...py:line` for lint and type errors)
  - Error: the key line of the message, verbatim.
  - Likely cause: one sentence, pointing at the source line if you located it. Say "unclear" rather than guess.

For coverage, list only the modules below the threshold with their percentage. Keep the report under 40 lines; quote output only where it identifies the failure. If everything passed, say so in one line with the counts. Never claim green if a step did not run.
