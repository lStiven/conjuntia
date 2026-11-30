# Pending hook change (proposed)

Claude cannot write to `.claude/hooks/` (guard.py), so this is a proposal for the author to review and apply. The scoped verification hooks (`verify.py`, `verify_web.py`, `format_web.py`, `.githooks/pre-push`) are already installed. Delete this folder once the change below is applied or declined.

## Protect the frontend lockfile in `guard.py`

`.claude/settings.json` already denies Edit and Write on `web/pnpm-lock.yaml`; this closes the shell side and keeps the frontend on pnpm.

In `protected_path`, after the `uv.lock` check:

```text
    if name == "pnpm-lock.yaml":
        return "pnpm-lock.yaml must be generated using pnpm."
```

In `PROTECTED_SHELL_PATH`, after `r"uv\.lock\b|"`:

```text
    r"pnpm-lock\.yaml\b|"
```

In `BLOCKED_COMMANDS`, next to the `pip install` entry:

```text
    (
        re.compile(r"\b(?:npm\s+(?:install|i|add|ci)|yarn\s+(?:add|install))\b", re.I),
        "Use pnpm (pnpm add, pnpm install) in web/ instead of npm or yarn.",
    ),
```

`pnpm install` and `pnpm add` still work: they rewrite the lockfile themselves and the command does not name it.
