"""Test impact selection: what a change can break, and so what the gate runs.

One rule for the pre-push hook and for CI (`just check-changed`, scripts/check-changed.sh): run
the tests of what the change touches and of whatever depends on it; a change with no code runs
no test. Decided by the author on 2026-12-13.

    python3 scripts/select_tests.py plan <base-commit> [--full]
        Prints the plan as shell assignments, for `eval`:
          api=none|some|all          the backend gate
          api_tests=(...)            pytest paths when api=some (may be empty: static checks only)
          api_modules=(...)          modules whose coverage is measured when api=some
          web=none|some|all          the frontend gate
          web_targets=(...)          files (relative to web/) whose dependent tests run
          web_coverage=(...)         coverage globs (relative to web/) when web=some
          contract=true|false        openapi.json changed: the client's changed files add targets
          summary=...                one line saying why
        --full (master after a merge): an area with any change runs whole; no change, nothing.

    python3 scripts/select_tests.py changed-files <old-dir> <new-dir>
        The files that differ or are new in <new-dir>, relative to it: the generated client of
        the old and the new contract, so a contract change targets only what it changed.

How each changed file counts (first rule that matches; RULES below):
  - Documentation and tooling with no code (*.md, docs/, .claude/, .devcontainer/, .githooks/,
    the e2e suites, which the gate does not run, compose.yaml, .gitignore, .env.example): nothing.
    Unless a check still sees it: a Python file there gets ruff and the type checks, a file
    under web/ (Markdown, the e2e suite, .prettierignore, .gitignore) gets the frontend's
    static checks.
  - A backend test, a module's CLAUDE.md or web/vitest.config.ts also runs this script's
    tests (SELECTOR_READS), which check the rules against the files tests read.
  - A file a named test runs or reads (NAMED_TESTS: a module's CLAUDE.md, export_openapi.py,
    check_env.py): those tests.
  - A backend module (`src/mi_conjunto/<m>/`, `tests/<m>/`): the tests of that module and of
    every module that depends on it, plus the root guards (GUARDS). Coverage is measured for the
    touched modules only, with every selected test: exactly the tests that can run their code.
  - `shared`, the app wiring, settings, database, `tests/conftest.py`, migrations, Python
    dependencies, the database role scripts: the whole backend (everything stands on them).
  - A root test (`tests/test_*.py`): that test. A developer script that no test runs
    (`scripts/create_*.py`, `scripts/run_jobs.py`): the static checks only.
  - The gate itself (justfile, CI, this script, check-changed.sh, module_coverage.py,
    test-lock.sh): this script's tests and both areas' static checks.
  - openapi.json: the contract test, and the frontend tests that use the generated client files
    the change altered (scripts/check-changed.sh generates both versions and compares them).
    A backend change that leaves openapi.json alone runs no frontend test: the web app knows
    the backend only through the contract, and the contract test (a guard) fails if a route
    changed without it.
  - `web/src/`: the frontend tests that import the changed files (`vitest related`); coverage for
    the touched units (WEB_UNITS, the same folders vitest.config.ts measures), with the tests
    of every file in them. `web/index.html`: static checks and build only. Any other web file
    (dependencies, configuration, test setup, `web/public/` and `web/src/styles/`, which tests
    read as text): the whole frontend.
  - Anything else: everything. An unknown file fails safe.
Static checks (lint, types, pyright, audit; format, typecheck, lint, build, audit) run whole
for every area that runs: they are fast and see across modules.

The module graph: a module depends on every module its source or its tests import
(`mi_conjunto.<x>`, `tests.<x>`), and on every module that reacts to its events or handles its
jobs through `main.py` (`bus.subscribe(Event, reaction)`, `{KIND: Handler(...)}`), because its
integration tests run the whole app and so that code.
"""

from __future__ import annotations

import ast
import filecmp
import re
import shlex
import subprocess
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE = Path("src") / "mi_conjunto"
TESTS = Path("tests")
BASE_MODULE = "shared"

# Root tests that guard every module: imports, the contract, migrations, RLS and the app as a
# whole (test_app, test_body_limits and the contract build the app with every route).
GUARDS = (
    "tests/test_architecture.py",
    "tests/test_openapi_contract.py",
    "tests/test_migrations.py",
    "tests/test_database_roles.py",
    "tests/test_app.py",
    "tests/test_body_limits.py",
)
SELECTOR_TESTS = ("tests/test_select_tests.py",)
# What the selector's own tests read to check the rules against the repository: the backend
# tests (the files they read), the module documents and vitest's coverage units. A change to
# them runs the selector's tests too. A web test that reads a file is caught by master's run.
SELECTOR_READS = "|".join(
    (r"tests/(?!e2e/).+\.py", r"src/mi_conjunto/[a-z_]+/CLAUDE\.md", r"web/vitest\.config\.ts")
)

# Files that are not module code but that named tests run or read: a change runs those tests.
# tests/test_select_tests.py checks that every file a test reads is selected for that test.
NAMED_TESTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (r"scripts/export_openapi\.py", ("tests/test_openapi_contract.py",)),
    (r"scripts/check_env\.py", ("tests/test_check_env.py",)),
    # The permission catalogue is checked against each module's CLAUDE.md, and the
    # architecture test requires one in every module.
    (
        r"src/mi_conjunto/[a-z_]+/CLAUDE\.md",
        ("tests/test_architecture.py", "tests/residents/unit/test_permission_catalogue.py"),
    ),
)

# Kinds of change.
NOTHING = "nothing"
API_ALL = "api-all"
API_STATIC = "api-static"
API_ROOT_TEST = "api-root-test"
API_NAMED = "api-named"
GATE = "gate"
MODULE_SOURCE = "module-source"
MODULE_TESTS = "module-tests"
CONTRACT = "contract"
WEB_SOURCE = "web-source"
WEB_STATIC = "web-static"
WEB_ALL = "web-all"
EVERYTHING = "everything"

RULES: tuple[tuple[str, str], ...] = (
    *((pattern, API_NAMED) for pattern, _ in NAMED_TESTS),
    # Prettier checks every file under web/ (Markdown too) and oxlint lints the e2e code there.
    # Prettier also skips what web/.gitignore ignores (the generated client).
    (r"web/.+\.md|web/e2e/.+|web/\.prettierignore|web/\.gitignore", WEB_STATIC),
    # Ruff checks every Python file in the repository, the hooks and the e2e suite included.
    (r"(docs|\.claude|\.devcontainer|\.githooks|tests/e2e)/.+\.py", API_STATIC),
    (r".*\.md", NOTHING),
    (r"(docs|\.claude|\.devcontainer|\.githooks|tests/e2e)/.*", NOTHING),
    (r"(.*/)?\.gitignore|\.env\.example|compose\.yaml", NOTHING),
    (r"justfile|\.github/.*", GATE),
    (r"scripts/(select_tests\.py|check-changed\.sh|module_coverage\.py|test-lock\.sh)", GATE),
    (r"scripts/(app-role-grants\.sql|create-app-role\.sh)", API_ALL),
    (r"scripts/(create_[a-z_]+|run_jobs)\.py", API_STATIC),
    (r"openapi\.json", CONTRACT),
    (r"src/mi_conjunto/[a-z_]+/.+", MODULE_SOURCE),
    (r"tests/test_[a-z_]+\.py", API_ROOT_TEST),
    (r"tests/[a-z_]+/.+", MODULE_TESTS),
    (r"src/.*|tests/.*|migrations/.*|alembic\.ini|pyproject\.toml|uv\.lock", API_ALL),
    # The global styles: tests read them as text (tokens.test.ts holds the palettes' contrast),
    # since Vitest empties a stylesheet it imports, so `vitest related` cannot see them.
    (r"web/src/styles/.+", WEB_ALL),
    (r"web/src/.+", WEB_SOURCE),
    (r"web/index\.html", WEB_STATIC),
    # Tests read public files as text (appearance-boot.js repeats appearance.ts), which
    # `vitest related` cannot see: the whole frontend runs.
    (r"web/.+", WEB_ALL),
)

# The folders whose coverage vitest.config.ts measures one by one (its `units`): keep in step.
WEB_UNITS: tuple[tuple[str, str], ...] = (
    (r"src/features/([^/]+)/.+", "src/features/{0}/**"),
    (r"src/api/[^/]+\.tsx?", "src/api/*.{ts,tsx}"),
    (r"src/auth/.+", "src/auth/**"),
    (r"src/components/.+", "src/components/**"),
    (r"src/routes/.+", "src/routes/**"),
)


def kind(path: str) -> str:
    for pattern, result in RULES:
        if re.fullmatch(pattern, path):
            return result
    return EVERYTHING


def named_tests(path: str) -> tuple[str, ...]:
    return next(tests for pattern, tests in NAMED_TESTS if re.fullmatch(pattern, path))


def modules(root: Path) -> list[str]:
    folder = root / PACKAGE
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if (p / "__init__.py").is_file())


def _imported(tree: ast.AST) -> Iterator[tuple[str, str]]:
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
    """The names an expression uses, following assignments (`voids = Void(...)`)."""
    found: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and child.id not in seen:
            found.add(child.id)
            if child.id in assigned:
                found |= _names(assigned[child.id], assigned, seen | {child.id})
    return found


def wiring(root: Path, known: list[str]) -> set[tuple[str, str]]:
    """(owner, handler) pairs wired in `main.py`: the owner's tests run the handler's code."""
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
            pairs |= {(o, h) for o in owners(key) for h in owners(value) if o != h}
    return {(o, h) for o, h in pairs if o in known and h in known}


def dependencies(root: Path, known: list[str]) -> dict[str, set[str]]:
    """For each module, the other modules whose code its source or its tests can run."""
    graph: dict[str, set[str]] = {}
    for module in known:
        uses: set[str] = set()
        for folder in (root / PACKAGE / module, root / TESTS / module):
            for file in folder.rglob("*.py"):
                tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
                uses |= {m for dotted, _ in _imported(tree) if (m := _module_of(dotted))}
        graph[module] = (uses & set(known)) - {module}
    for owner_module, handler in wiring(root, known):
        graph[owner_module].add(handler)
    return graph


def dependents(touched: set[str], graph: dict[str, set[str]]) -> set[str]:
    """The touched modules and every module that depends on them, directly or not."""
    result = set(touched)
    while grown := {m for m, uses in graph.items() if uses & result} - result:
        result |= grown
    return result


def web_unit(path: str) -> str | None:
    """The coverage glob of the unit a web file (relative to web/) belongs to, if any."""
    for pattern, glob in WEB_UNITS:
        if match := re.fullmatch(pattern, path):
            # Not str.format: the globs hold braces of their own ({ts,tsx}).
            return glob.replace("{0}", match.group(1)) if match.groups() else glob
    return None


def unit_files(web_root: Path, glob: str) -> list[str]:
    """The source files of a unit, so its whole coverage is measured, not only the changed file."""
    found = web_root.glob(glob.replace("**", "**/*").replace("{ts,tsx}", "ts*"))
    return sorted(
        p.relative_to(web_root).as_posix()
        for p in found
        if p.is_file() and p.suffix in (".ts", ".tsx")
    )


@dataclass
class Plan:
    api: str = "none"
    api_tests: set[str] = field(default_factory=set)
    api_modules: set[str] = field(default_factory=set)
    web: str = "none"
    web_targets: set[str] = field(default_factory=set)
    web_coverage: set[str] = field(default_factory=set)
    contract: bool = False
    reasons: list[str] = field(default_factory=list)

    def need_api(self, everything: bool = False) -> None:
        self.api = "all" if everything or self.api == "all" else "some"

    def need_web(self, everything: bool = False) -> None:
        self.web = "all" if everything or self.web == "all" else "some"

    def full(self) -> None:
        """Master after a merge: an area that runs at all runs whole."""
        if self.api != "none":
            self.api = "all"
        if self.web != "none":
            self.web = "all"

    def lines(self) -> list[str]:
        def array(values: Iterable[str]) -> str:
            return "(" + " ".join(shlex.quote(v) for v in sorted(values)) + ")"

        api_some = self.api == "some"
        web_some = self.web == "some"
        return [
            f"api={self.api}",
            f"api_tests={array(self.api_tests if api_some else ())}",
            f"api_modules={array(self.api_modules if api_some else ())}",
            f"web={self.web}",
            f"web_targets={array(self.web_targets if web_some else ())}",
            f"web_coverage={array(self.web_coverage if web_some else ())}",
            f"contract={'true' if self.contract and web_some else 'false'}",
            f"summary={shlex.quote('; '.join(self.reasons) or 'no code changed')}",
        ]


def plan(changed: Iterable[str], root: Path) -> Plan:  # noqa: C901 - debt from before C90 (2026-12-15)
    known = modules(root)
    result = Plan()
    touched: set[str] = set()
    for path in changed:
        what = kind(path)
        if what == NOTHING:
            continue
        result.reasons.append(f"{path}: {what}")
        if re.fullmatch(SELECTOR_READS, path):
            result.need_api()
            result.api_tests.update(SELECTOR_TESTS)
        if what == EVERYTHING:
            result.need_api(everything=True)
            result.need_web(everything=True)
        elif what == API_ALL:
            result.need_api(everything=True)
        elif what == API_STATIC:
            result.need_api()
        elif what == API_ROOT_TEST:
            result.need_api()
            result.api_tests.add(path)
        elif what == API_NAMED:
            result.need_api()
            result.api_tests.update(named_tests(path))
        elif what == GATE:
            # The gate's own tests, and both areas' static checks: the runner drives them all.
            result.need_api()
            result.api_tests.update(SELECTOR_TESTS)
            result.need_web()
        elif what in (MODULE_SOURCE, MODULE_TESTS):
            module = Path(path).parts[2 if what == MODULE_SOURCE else 1]
            if module not in known or module == BASE_MODULE:
                result.need_api(everything=True)  # `shared`, or a module that is gone or new
            else:
                result.need_api()
                touched.add(module)
        elif what == CONTRACT:
            result.need_api()
            result.api_tests.add("tests/test_openapi_contract.py")
            result.need_web()
            result.contract = True
        elif what == WEB_SOURCE:
            result.need_web()
            web_path = path.removeprefix("web/")
            result.web_targets.add(web_path)
            if unit := web_unit(web_path):
                result.web_coverage.add(unit)
        elif what == WEB_STATIC:
            result.need_web()
        elif what == WEB_ALL:
            result.need_web(everything=True)

    if touched and result.api == "some":
        try:
            graph = dependencies(root, known)
        except SyntaxError as error:
            # A file that does not parse hides its imports: rule nothing out. Lint and the type
            # checks, which run in any case, report the syntax error itself.
            result.need_api(everything=True)
            result.reasons.append(f"{error.filename or 'a file'} does not parse: whole backend")
        else:
            selected = dependents(touched, graph)
            result.api_tests.update(f"tests/{m}" for m in sorted(selected))
            result.api_tests.update(GUARDS)
            result.api_modules = touched
            result.reasons.append(f"modules tested: {' '.join(sorted(selected))}")
    for unit in result.web_coverage:
        result.web_targets.update(unit_files(root / "web", unit))
    # A deleted test, or a module with no tests yet, has nothing to run: pytest would refuse the
    # missing path. A deleted web file is left to the type check, which sees whoever imported it.
    result.api_tests = {t for t in result.api_tests if (root / t).exists()}
    result.web_targets = {t for t in result.web_targets if (root / "web" / t).exists()}
    return result


def changed_files(base: str) -> list[str]:
    def git(*args: str) -> list[str]:
        out = subprocess.run(["git", *args], check=True, capture_output=True, text=True)
        return out.stdout.split("\0")

    # --no-renames: a file moved between modules counts in both, the one that lost it too.
    # -z: paths come raw, never quoted (spaces, accents).
    files = git("diff", "--name-only", "--no-renames", "-z", base) + git(
        "ls-files", "--others", "--exclude-standard", "-z"
    )
    return sorted({f for f in files if f})


def differing(old: Path, new: Path) -> list[str]:
    """Files of `new` that `old` lacks or holds with other content, relative to `new`."""
    found: list[str] = []
    for file in sorted(p for p in new.rglob("*") if p.is_file()):
        relative = file.relative_to(new)
        before = old / relative
        if not before.is_file() or not filecmp.cmp(before, file, shallow=False):
            found.append(relative.as_posix())
    return found


def main(arguments: list[str]) -> int:
    match arguments:
        case ["plan", base]:
            print("\n".join(plan(changed_files(base), Path.cwd()).lines()))
        case ["plan", base, "--full"]:
            result = plan(changed_files(base), Path.cwd())
            result.full()
            print("\n".join(result.lines()))
        case ["changed-files", old, new]:
            print("\n".join(differing(Path(old), Path(new))))
        case _:
            print(__doc__, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
