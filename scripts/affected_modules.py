"""Which backend modules can a change break? The pre-push hook tests only those.

Usage: python scripts/affected_modules.py <base-commit>

Run from the repository root. Compares the working tree (plus untracked files) with
<base-commit> and prints one line: `all`, or the affected modules separated by spaces
(an empty line when no module is affected, e.g. only documentation or a root test changed).

A module is affected when one of its files changed (`src/mi_conjunto/<module>/` or
`tests/<module>/`) or when it imports, directly or through other modules, one that is. The
graph is read from the imports of `src/mi_conjunto/<module>/` and `tests/<module>/`
(`mi_conjunto.<x>` and `tests.<x>`). `shared` is the base every module and the test fixtures
stand on, so a change in it runs everything.

Anything that is not a module's own file and is not documentation, the web app or a root
test (`tests/test_*.py`, which always run) affects everything: the app wiring, settings,
`tests/conftest.py`, migrations, dependencies, scripts, the justfile, CI. Failing safe beats
skipping a test. CI never uses this script: it always runs the whole suite.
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


def _imported(file: Path) -> Iterable[str]:
    tree = ast.parse(file.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module


def dependencies(root: Path, known: list[str]) -> dict[str, set[str]]:
    """For each module, the other modules its source or its tests import."""
    graph: dict[str, set[str]] = {}
    for module in known:
        uses: set[str] = set()
        for folder in (root / PACKAGE / module, root / TESTS / module):
            for file in folder.rglob("*.py"):
                for name in _imported(file):
                    parts = name.split(".")
                    if len(parts) > 1 and parts[0] in ("mi_conjunto", "tests"):
                        uses.add(parts[1])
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
        return out.stdout.splitlines()

    files = git("diff", "--name-only", base) + git("ls-files", "--others", "--exclude-standard")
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
