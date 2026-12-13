"""Whose unit tests can a change break? The pre-push hook runs only those.

Usage: python scripts/affected_modules.py <base-commit>

Run from the repository root. Compares the working tree (plus untracked files) with
<base-commit> and prints one line: `all`, or the affected modules separated by spaces
(an empty line when no module is affected, e.g. only documentation or a root test changed).

A module is affected when one of its files changed (`src/mi_conjunto/<module>/` or
`tests/<module>/`) or when it imports, directly or through other modules, one that is. The
graph is read from the imports of `src/mi_conjunto/<module>/` and `tests/<module>/`
(`mi_conjunto.<x>` and `tests.<x>`). `shared` is the base every module and the test fixtures
stand on, so a change in it runs everything.

The graph is right for unit tests, which run a module's code and what it imports. It is not
for integration tests: they run the whole app, where `main.py` wires one module's reactions
and job handlers to another's events and jobs, so every module's integration tests can run
almost any other module. That is why the pre-push hook runs no integration test and CI runs
them all (decided 2026-12-13).

Anything that is not a module's own file and is not documentation, the web app or a root
test (`tests/test_*.py`) affects everything: the app wiring, settings, `tests/conftest.py`,
migrations, dependencies, scripts, the justfile, CI. Failing safe beats skipping a test.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

PACKAGE = Path("src") / "mi_conjunto"
TESTS = Path("tests")
ALL = "all"
BASE = "shared"

# Documentation and tooling config that ships no code (the same list as changed-areas.sh),
# the web app (its own gate) and the contract (checked by a root test, which always runs).
IGNORED = re.compile(
    r"(.*\.md|\.claude/.*|\.githooks/.*|\.devcontainer/.*|\.gitignore|\.env\.example"
    r"|web/.*|openapi\.json)"
)
ROOT_TEST = re.compile(r"tests/test_[^/]*\.py")


def modules(root: Path) -> list[str]:
    return sorted(p.name for p in (root / PACKAGE).iterdir() if (p / "__init__.py").is_file())


def _imported(tree: ast.AST) -> Iterable[str]:
    """Each imported dotted name."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            # `from mi_conjunto import residents` names the module in the alias.
            yield from (f"{node.module}.{alias.name}" for alias in node.names)


def _module_of(dotted: str) -> str | None:
    parts = dotted.split(".")
    return parts[1] if len(parts) > 1 and parts[0] in ("mi_conjunto", "tests") else None


def dependencies(root: Path, known: list[str]) -> dict[str, set[str]]:
    """For each module, the other modules its source or its tests import."""
    graph: dict[str, set[str]] = {}
    for module in known:
        uses: set[str] = set()
        for folder in (root / PACKAGE / module, root / TESTS / module):
            for file in folder.rglob("*.py"):
                tree = ast.parse(file.read_text(encoding="utf-8"))
                uses |= {m for dotted in _imported(tree) if (m := _module_of(dotted))}
        graph[module] = (uses & set(known)) - {module}
    return graph


def owner(path: str, known: list[str]) -> str | None:
    """The module a changed file belongs to, `""` for one that affects none, None for all."""
    if IGNORED.fullmatch(path) or ROOT_TEST.fullmatch(path):
        return ""
    parts = Path(path).parts
    if parts[:2] == PACKAGE.parts and len(parts) > 3 and parts[2] in known:
        return parts[2]
    if parts[:1] == TESTS.parts and len(parts) > 2 and parts[1] in known:
        return parts[1]
    return None


def affected(changed: Iterable[str], root: Path) -> list[str] | None:
    """The modules to test, sorted, or None when everything must run."""
    known = modules(root)
    touched: set[str] = set()
    for path in changed:
        module = owner(path, known)
        if module is None or module == BASE:
            return None
        if module:
            touched.add(module)

    graph = dependencies(root, known)
    result = set(touched)
    grew = True
    while grew:
        dependents = {m for m, uses in graph.items() if uses & result} - result
        result |= dependents
        grew = bool(dependents)
    return sorted(result)


def changed_files(base: str) -> list[str]:
    def git(*args: str) -> list[str]:
        out = subprocess.run(["git", *args], check=True, capture_output=True, text=True)
        return out.stdout.split("\0")

    # --no-renames: a file moved between modules counts in both, the one that lost it too.
    # -z: paths come raw, never quoted (non-ASCII, spaces).
    files = git("diff", "--name-only", "--no-renames", "-z", base) + git(
        "ls-files", "--others", "--exclude-standard", "-z"
    )
    return sorted({f for f in files if f})


def main(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print("usage: affected_modules.py <base-commit>", file=sys.stderr)
        return 2
    result = affected(changed_files(arguments[0]), Path.cwd())
    print(ALL if result is None else " ".join(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
