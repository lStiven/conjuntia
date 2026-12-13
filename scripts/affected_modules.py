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

Imports are not the only coupling: `main.py` wires one module's reactions to another's
events (`bus.subscribe(Event, reaction)`) and one module's job kinds to another's handlers
(the `{KIND: Handler(...)}` mapping), and every integration test runs the whole app. So the
module that publishes an event, or owns a job kind, also depends on the modules that react to
it or handle it: its tests run their code. A wiring the script cannot read this way (a
subscription outside `main.py`, a dynamic import) is a known limit; CI runs everything.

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


def _imported(tree: ast.AST) -> Iterable[tuple[str, str]]:
    """Each imported dotted name, with the local name it is bound to."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, alias.asname or alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            for alias in node.names:
                # `from mi_conjunto import residents` names the module in the alias.
                yield f"{node.module}.{alias.name}", alias.asname or alias.name


def _module_of(dotted: str) -> str | None:
    parts = dotted.split(".")
    return parts[1] if len(parts) > 1 and parts[0] in ("mi_conjunto", "tests") else None


def _names(node: ast.AST, assigned: dict[str, ast.expr], seen: frozenset[str]) -> set[str]:
    """The names an expression uses, following local assignments (`voids = Void(...)`)."""
    found: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and child.id not in seen:
            found.add(child.id)
            if child.id in assigned:
                found |= _names(assigned[child.id], assigned, seen | {child.id})
    return found


def wiring(root: Path, known: list[str]) -> set[tuple[str, str]]:
    """(owner, user) pairs from `main.py`: the owner's tests run the user's code."""
    main = root / PACKAGE / "main.py"
    if not main.is_file():
        return set()
    tree = ast.parse(main.read_text(encoding="utf-8"))
    origin = {local: m for dotted, local in _imported(tree) if (m := _module_of(dotted))}
    assigned = {
        target.id: node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }

    def owners(node: ast.AST) -> set[str]:
        return {origin[n] for n in _names(node, assigned, frozenset()) if n in origin}

    pairs: set[tuple[str, str]] = set()
    for node in ast.walk(tree):
        wired: list[tuple[ast.AST, ast.AST]] = []
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "subscribe"
            and len(node.args) == 2
        ):
            wired.append((node.args[0], node.args[1]))
        elif isinstance(node, ast.Dict):
            wired += [(k, v) for k, v in zip(node.keys, node.values, strict=True) if k]
        for key, value in wired:
            pairs |= {(o, u) for o in owners(key) for u in owners(value) if o != u}
    return {(o, u) for o, u in pairs if o in known and u in known}


def dependencies(root: Path, known: list[str]) -> dict[str, set[str]]:
    """For each module, the other modules whose code its source or its tests can run."""
    graph: dict[str, set[str]] = {}
    for module in known:
        uses: set[str] = set()
        for folder in (root / PACKAGE / module, root / TESTS / module):
            for file in folder.rglob("*.py"):
                tree = ast.parse(file.read_text(encoding="utf-8"))
                uses |= {m for dotted, _ in _imported(tree) if (m := _module_of(dotted))}
        graph[module] = (uses & set(known)) - {module}
    for owner_module, user in wiring(root, known):
        graph[owner_module].add(user)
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
