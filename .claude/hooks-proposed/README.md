# Frontend hooks (proposed)

Claude cannot write to `.claude/hooks/` or `.claude/settings.json`, so these are proposals for the author to review and install. Delete this folder once they are installed.

## 1. Copy the scripts

```sh
cp .claude/hooks-proposed/format_web.py .claude/hooks-proposed/verify_web.py .claude/hooks/
```

- `format_web.py` (after each Edit/Write): Prettier and safe oxlint fixes on the edited file under `web/`, then oxlint without type information on it. The counterpart of `format_python.py`. Skips generated files and does nothing until `web/node_modules` exists.
- `verify_web.py` (session start and end of each turn): when `web/` or `openapi.json` changed, runs `pnpm typecheck` (which regenerates the client and the route tree), `pnpm lint` (type-aware) and `vitest related` on the changed files (all tests when a config, the contract or `web/tests` changed). Its own state file, so it never overwrites `verify.py`'s. Per-feature coverage stays in `just web-check`.

## 2. Protect the frontend lockfile in `guard.py`

In `protected_path`, after the `uv.lock` check:

```text
    if name == "pnpm-lock.yaml":
        return "pnpm-lock.yaml must be generated using pnpm."
```

In `PROTECTED_SHELL_PATH`, after `r"uv\.lock\b|"`:

```text
    r"pnpm-lock\.yaml\b|"
```

In `BLOCKED_COMMANDS`, next to the `pip install` entry, so the frontend only uses pnpm:

```text
    (
        re.compile(r"\b(?:npm\s+(?:install|i|add|ci)|yarn\s+(?:add|install))\b", re.I),
        "Use pnpm (pnpm add, pnpm install) in web/ instead of npm or yarn.",
    ),
```

`pnpm install` and `pnpm add` still work: they rewrite the lockfile themselves and the command does not name it.

## 3. Register them in `.claude/settings.json`

Add to `permissions.deny`:

```json
"Edit(web/pnpm-lock.yaml)",
"Write(web/pnpm-lock.yaml)"
```

Add one entry to each of these arrays inside `hooks`, next to the Python ones:

```json
"SessionStart": [
  { "hooks": [ { "type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/verify_web.py\" start", "timeout": 30 } ] }
],
"PostToolUse": [
  { "matcher": "Edit|Write", "hooks": [ { "type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/format_web.py\"", "timeout": 120 } ] }
],
"Stop": [
  { "hooks": [ { "type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/verify_web.py\" stop", "timeout": 900, "statusMessage": "Verifying changed frontend files (typecheck, oxlint, vitest)..." } ] }
]
```

## 4. Mention them in the root `CLAUDE.md`

In "Hooks", add: "`format_web.py` and `verify_web.py` do the same for `web/` (Prettier and oxlint after each edit; typecheck, type-aware lint and related tests at the end of each turn)."
