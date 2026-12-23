"""`scripts/select_tests.py` plans what the gate runs: the tests of what a change touches and of
whatever depends on it, nothing when no code changed (pre-push and CI alike)."""

import importlib.util
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "select_tests.py"

# Inside a git hook (the pre-push runs these tests) git exports GIT_DIR, GIT_INDEX_FILE and
# friends, pointing at the real repository: inherited, they would make every git command here
# act on it instead of the temporary one. Each subprocess gets the environment without them.
CLEAN_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

GUARDS = {
    "tests/test_architecture.py",
    "tests/test_openapi_contract.py",
    "tests/test_migrations.py",
    "tests/test_database_roles.py",
    "tests/test_app.py",
    "tests/test_body_limits.py",
}
CATALOGUE_TEST = "tests/residents/unit/test_permission_catalogue.py"
# The selector's own tests read the backend tests and the module documents (bottom section).
SELECTOR = {"tests/test_select_tests.py"}

# The real layout in small: `base` <- `middle` <- `top` by imports; `reader` uses `middle` only
# from its tests; `alone` imports nothing. main.py wires `top`'s reaction to an event of `alone`
# and `handler`'s handler to a job kind of `notified`.
MAIN = """\
from mi_conjunto.alone.api import AloneHappened
from mi_conjunto.top.api import TopReaction
from mi_conjunto.notified.api import NOTIFY
from mi_conjunto.handler.api import NotifyHandler as Handler

def subscribe_reactions(bus, clock):
    reaction = TopReaction(clock)
    bus.subscribe(AloneHappened, reaction.on_it)

def job_handlers(clock):
    return {NOTIFY: Handler(clock)}
"""
SOURCES = {
    "README.md": "",
    "openapi.json": "{}\n",
    "justfile": "",
    "pyproject.toml": "",
    "scripts/export_openapi.py": "",
    "scripts/create_platform_admin.py": "",
    "scripts/check_env.py": "",
    "src/mi_conjunto/__init__.py": "",
    "src/mi_conjunto/main.py": MAIN,
    "src/mi_conjunto/shared/__init__.py": "",
    "src/mi_conjunto/base/__init__.py": "from mi_conjunto.shared import api\n",
    "src/mi_conjunto/middle/__init__.py": "",
    "src/mi_conjunto/middle/application/use.py": "from mi_conjunto.base.api import thing\n",
    "src/mi_conjunto/top/__init__.py": "import mi_conjunto.middle.api\nfrom . import local\n",
    "src/mi_conjunto/alone/__init__.py": "",
    "src/mi_conjunto/reader/__init__.py": "",
    "src/mi_conjunto/notified/__init__.py": "",
    "src/mi_conjunto/handler/__init__.py": "",
    "tests/conftest.py": "",
    "tests/test_check_env.py": "",
    "tests/test_select_tests.py": "",
    **{guard: "" for guard in GUARDS},
    "tests/reader/unit/test_x.py": "from tests.middle.support import helper\n",
    "tests/middle/support.py": "",
    CATALOGUE_TEST: "",
    **{f"tests/{m}/unit/test_{m}.py": "" for m in ("base", "top", "alone", "notified", "handler")},
    "web/package.json": "{}\n",
    "web/index.html": "",
    "web/src/main.tsx": "",
    "web/src/features/rules/RulesPage.tsx": "",
    "web/src/features/rules/RulesPage.test.tsx": "",
    "web/src/features/rules/parts/Row.tsx": "",
    "web/src/features/rules/rules.css": "",
    "web/src/api/client.ts": "",
}


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=repo,
        env=CLEAN_ENV,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    for name, content in SOURCES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def _run(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["python3", "-I", str(SCRIPT), *args],
        cwd=repo,
        env=CLEAN_ENV,
        check=False,
        capture_output=True,
        text=True,
    )


Plan = dict[str, str | set[str]]


def _plan(repo: Path, *changed: str, full: bool = False) -> Plan:
    for name in changed:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as file:
            file.write("\n")  # a change that keeps every kind of file valid
    result = _run(repo, "plan", "HEAD", *(["--full"] if full else []))
    assert result.returncode == 0, result.stderr
    plan: Plan = {}
    for line in result.stdout.splitlines():
        key, _, value = line.partition("=")
        if value.startswith("("):
            plan[key] = set(shlex.split(value[1:-1]))
        else:
            plan[key] = shlex.split(value)[0] if value else ""
    return plan


def _areas(plan: Plan) -> tuple[object, object]:
    return plan["api"], plan["web"]


# --- nothing ---------------------------------------------------------------------------------


def test_no_change_runs_nothing(repo: Path) -> None:
    assert _areas(_plan(repo)) == ("none", "none")


@pytest.mark.parametrize(
    "file",
    [
        "README.md",
        "ROADMAP.md",
        "docs/design/x.html",
        ".claude/settings.json",
        ".claude/plans/x.md",
        ".devcontainer/devcontainer.json",
        ".githooks/pre-push",
        "tests/e2e/README.md",
        ".gitignore",
        ".env.example",
        "compose.yaml",
    ],
)
def test_documentation_and_tooling_with_no_code_run_nothing(repo: Path, file: str) -> None:
    assert _areas(_plan(repo, file)) == ("none", "none")


@pytest.mark.parametrize(
    "file", [".claude/hooks/guard.py", "tests/e2e/api/test_x.py", "docs/tool.py"]
)
def test_python_tooling_runs_the_backend_static_checks_that_see_it(repo: Path, file: str) -> None:
    # Ruff checks every Python file in the repository, pyright every one under tests/.
    plan = _plan(repo, file)
    assert _areas(plan) == ("some", "none")
    assert plan["api_tests"] == set()


@pytest.mark.parametrize(
    "file",
    [
        "web/CLAUDE.md",
        "web/ROADMAP.md",
        "web/e2e/x.spec.ts",
        "web/.prettierignore",
        "web/.gitignore",  # Prettier skips what it ignores
    ],
)
def test_web_documentation_and_tooling_run_the_frontend_static_checks(
    repo: Path, file: str
) -> None:
    # Prettier checks every file under web/, Markdown included; oxlint lints the e2e code.
    plan = _plan(repo, file)
    assert _areas(plan) == ("none", "some")
    assert plan["web_targets"] == set()


def test_a_module_claude_md_runs_the_tests_that_read_it(repo: Path) -> None:
    # The permission catalogue is checked against it; the architecture test requires it.
    plan = _plan(repo, "src/mi_conjunto/top/CLAUDE.md")
    assert _areas(plan) == ("some", "none")
    assert plan["api_tests"] == {"tests/test_architecture.py", CATALOGUE_TEST} | SELECTOR
    assert plan["api_modules"] == set()


# --- backend modules ---------------------------------------------------------------------------


def test_a_module_nobody_depends_on_runs_its_tests_and_the_guards(repo: Path) -> None:
    plan = _plan(repo, "src/mi_conjunto/reader/__init__.py")
    assert _areas(plan) == ("some", "none")
    assert plan["api_tests"] == {"tests/reader"} | GUARDS
    assert plan["api_modules"] == {"reader"}


def test_a_change_runs_every_module_that_depends_on_it_even_indirectly(repo: Path) -> None:
    # middle and top import base; reader uses middle's tests; alone's tests run top's reaction.
    plan = _plan(repo, "src/mi_conjunto/base/__init__.py")
    assert (
        plan["api_tests"]
        == {"tests/base", "tests/middle", "tests/reader", "tests/top", "tests/alone"} | GUARDS
    )
    assert plan["api_modules"] == {"base"}


def test_imports_from_a_modules_tests_count(repo: Path) -> None:
    plan = _plan(repo, "tests/middle/support.py")
    assert plan["api_tests"] == (
        {"tests/middle", "tests/reader", "tests/top", "tests/alone"} | GUARDS | SELECTOR
    )


def test_a_new_module_runs_its_own_tests(repo: Path) -> None:
    plan = _plan(repo, "src/mi_conjunto/brand_new/__init__.py", "tests/brand_new/unit/test_n.py")
    assert plan["api_tests"] == {"tests/brand_new"} | GUARDS | SELECTOR


def test_a_new_module_with_no_tests_yet_runs_only_the_guards(repo: Path) -> None:
    plan = _plan(repo, "src/mi_conjunto/brand_new/__init__.py")
    assert plan["api_tests"] == GUARDS
    assert plan["api_modules"] == {"brand_new"}  # and its coverage is measured: 0 % fails


def test_a_deleted_root_test_runs_only_the_selector_tests(repo: Path) -> None:
    # Nothing left to run of its own; the selector's tests check what the rest still reads.
    _git(repo, "rm", "-q", "tests/test_app.py")
    plan = _plan(repo)
    assert _areas(plan) == ("some", "none")
    assert plan["api_tests"] == SELECTOR


def test_a_deleted_web_file_is_no_target(repo: Path) -> None:
    _git(repo, "rm", "-q", "web/src/main.tsx")
    plan = _plan(repo)
    assert _areas(plan) == ("none", "some")
    assert plan["web_targets"] == set()


def test_a_deleted_module_runs_the_whole_backend(repo: Path) -> None:
    _git(repo, "rm", "-q", "-r", "src/mi_conjunto/reader")
    assert _areas(_plan(repo)) == ("all", "none")


@pytest.mark.parametrize(
    ("handler", "owner"),
    [("top", "alone"), ("handler", "notified")],
    ids=["reaction-to-an-event", "handler-of-a-job"],
)
def test_the_module_whose_events_or_jobs_another_handles_runs_too(
    repo: Path, handler: str, owner: str
) -> None:
    # `owner` imports nothing, but its integration tests run the whole app and so the handler.
    plan = _plan(repo, f"src/mi_conjunto/{handler}/__init__.py")
    assert f"tests/{owner}" in plan["api_tests"]


def test_handling_an_event_adds_no_dependency_the_other_way(repo: Path) -> None:
    plan = _plan(repo, "src/mi_conjunto/alone/__init__.py")
    assert plan["api_tests"] == {"tests/alone"} | GUARDS


def test_a_backend_change_that_keeps_the_contract_runs_no_frontend_test(repo: Path) -> None:
    assert _plan(repo, "src/mi_conjunto/top/routes.py")["web"] == "none"


def test_a_file_moved_between_modules_counts_in_both(repo: Path) -> None:
    (repo / "src/mi_conjunto/alone/x.py").write_text("x = 1\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "x")
    _git(repo, "mv", "src/mi_conjunto/alone/x.py", "src/mi_conjunto/top/x.py")
    assert _plan(repo)["api_modules"] == {"alone", "top"}


def test_a_path_with_spaces_and_accents_is_read_whole(repo: Path) -> None:
    assert _plan(repo, "src/mi_conjunto/alone/día uno.py")["api_modules"] == {"alone"}


@pytest.mark.parametrize(
    "file",
    [
        "src/mi_conjunto/shared/__init__.py",
        "src/mi_conjunto/main.py",
        "src/mi_conjunto/settings.py",
        "tests/conftest.py",
        "tests/shared/unit/test_x.py",
        "migrations/versions/x.py",
        "alembic.ini",
        "pyproject.toml",
        "uv.lock",
        "scripts/app-role-grants.sql",
        "scripts/create-app-role.sh",
    ],
)
def test_what_every_module_stands_on_runs_the_whole_backend(repo: Path, file: str) -> None:
    assert _areas(_plan(repo, file)) == ("all", "none")


# --- root tests and scripts --------------------------------------------------------------------


def test_a_root_test_runs_itself(repo: Path) -> None:
    plan = _plan(repo, "tests/test_app.py")
    assert plan["api_tests"] == {"tests/test_app.py"} | SELECTOR
    assert plan["api_modules"] == set()


def test_the_contract_script_runs_the_contract_test(repo: Path) -> None:
    assert _plan(repo, "scripts/export_openapi.py")["api_tests"] == {
        "tests/test_openapi_contract.py"
    }


def test_the_environment_check_runs_its_test(repo: Path) -> None:
    assert _plan(repo, "scripts/check_env.py")["api_tests"] == {"tests/test_check_env.py"}


def test_a_developer_script_runs_only_the_static_checks(repo: Path) -> None:
    plan = _plan(repo, "scripts/create_platform_admin.py")
    assert _areas(plan) == ("some", "none")
    assert plan["api_tests"] == set()


@pytest.mark.parametrize(
    "file",
    [
        "justfile",
        ".github/workflows/ci.yml",
        "scripts/select_tests.py",
        "scripts/check-changed.sh",
        "scripts/module_coverage.py",
        "scripts/test-lock.sh",
    ],
)
def test_the_gate_runs_the_selector_tests_and_both_static_checks(repo: Path, file: str) -> None:
    plan = _plan(repo, file)
    assert _areas(plan) == ("some", "some")
    assert plan["api_tests"] == {"tests/test_select_tests.py"}
    assert plan["web_targets"] == set()


# --- the contract and the frontend -------------------------------------------------------------


def test_the_contract_runs_its_test_and_the_frontend_through_the_generated_client(
    repo: Path,
) -> None:
    plan = _plan(repo, "openapi.json")
    assert _areas(plan) == ("some", "some")
    assert plan["api_tests"] == {"tests/test_openapi_contract.py"}
    assert plan["contract"] == "true"
    assert plan["web_targets"] == set()


def test_a_feature_file_runs_the_tests_of_its_whole_feature_and_measures_it(repo: Path) -> None:
    plan = _plan(repo, "web/src/features/rules/parts/Row.tsx")
    assert _areas(plan) == ("none", "some")
    assert plan["web_targets"] == {
        "src/features/rules/RulesPage.tsx",
        "src/features/rules/RulesPage.test.tsx",
        "src/features/rules/parts/Row.tsx",
    }
    assert plan["web_coverage"] == {"src/features/rules/**"}
    assert plan["contract"] == "false"


def test_a_style_file_runs_the_tests_that_import_it(repo: Path) -> None:
    plan = _plan(repo, "web/src/features/rules/rules.css")
    assert "src/features/rules/rules.css" in plan["web_targets"]


def test_a_shared_api_file_is_measured_as_its_unit(repo: Path) -> None:
    assert _plan(repo, "web/src/api/client.ts")["web_coverage"] == {"src/api/*.{ts,tsx}"}


def test_a_web_file_outside_the_units_is_a_target_with_no_coverage(repo: Path) -> None:
    plan = _plan(repo, "web/src/main.tsx")
    assert plan["web_targets"] == {"src/main.tsx"}
    assert plan["web_coverage"] == set()


def test_the_page_shell_runs_only_the_static_checks_and_build(repo: Path) -> None:
    plan = _plan(repo, "web/index.html")
    assert _areas(plan) == ("none", "some")
    assert plan["web_targets"] == set()


@pytest.mark.parametrize(
    "file",
    [
        "web/package.json",
        "web/pnpm-lock.yaml",
        "web/tests/setup.ts",
        "web/public/appearance-boot.js",  # a test reads it as text: no import to follow
    ],
)
def test_frontend_dependencies_and_configuration_run_the_whole_frontend(
    repo: Path, file: str
) -> None:
    assert _areas(_plan(repo, file)) == ("none", "all")


def test_the_vitest_configuration_also_runs_the_selector_tests(repo: Path) -> None:
    # Its coverage units must stay the selector's WEB_UNITS, which a selector test checks.
    plan = _plan(repo, "web/vitest.config.ts")
    assert _areas(plan) == ("some", "all")
    assert plan["api_tests"] == SELECTOR


# --- everything else ---------------------------------------------------------------------------


def test_a_python_file_that_does_not_parse_runs_the_whole_backend(repo: Path) -> None:
    # The graph cannot be read, so nothing can be ruled out; lint and types report the syntax.
    (repo / "src/mi_conjunto/alone/__init__.py").write_text("def broken(:\n")
    assert _areas(_plan(repo)) == ("all", "none")


def test_an_unknown_file_runs_everything(repo: Path) -> None:
    assert _areas(_plan(repo, "something-unknown.xyz")) == ("all", "all")


def test_one_broad_file_wins_over_a_narrow_one(repo: Path) -> None:
    assert _areas(_plan(repo, "src/mi_conjunto/alone/x.py", "pyproject.toml")) == ("all", "none")


def test_full_runs_whole_each_area_that_runs(repo: Path) -> None:
    plan = _plan(repo, "src/mi_conjunto/alone/x.py", full=True)
    assert _areas(plan) == ("all", "none")
    assert plan["api_tests"] == set()


def test_full_with_no_code_still_runs_nothing(repo: Path) -> None:
    assert _areas(_plan(repo, "docs/x.md", full=True)) == ("none", "none")


def test_a_committed_change_is_compared_with_the_base(repo: Path) -> None:
    _git(repo, "switch", "-q", "-c", "feature")
    (repo / "src/mi_conjunto/alone/__init__.py").write_text("x = 1\n")
    _git(repo, "commit", "-qam", "alone")
    result = _run(repo, "plan", "HEAD~1")
    assert "api_modules=(alone)" in result.stdout.splitlines()


def test_the_plan_is_valid_shell(repo: Path) -> None:
    _plan(repo, "src/mi_conjunto/alone/día uno.py", "web/src/features/rules/parts/Row.tsx")
    out = subprocess.run(
        [
            "bash",
            "-euc",
            f'eval "$(python3 -I {SCRIPT} plan HEAD)"; '
            'echo "${#api_tests[@]} ${#web_targets[@]} $api $web $contract"',
        ],
        cwd=repo,
        env=CLEAN_ENV,
        check=True,
        capture_output=True,
        text=True,
    )
    assert out.stdout.split() == [str(1 + len(GUARDS)), "3", "some", "some", "false"]


def test_wrong_arguments_are_refused(repo: Path) -> None:
    assert _run(repo, "plan").returncode == 2


# --- the generated client of two contracts ----------------------------------------------------


def test_changed_files_lists_what_differs_or_is_new(tmp_path: Path) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    for root, files in (
        (old, {"a/a.ts": "1", "model/same.ts": "s", "gone.ts": "g"}),
        (new, {"a/a.ts": "2", "model/same.ts": "s", "b/b.ts": "n"}),
    ):
        for name, content in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(content)
    result = _run(tmp_path, "changed-files", str(old), str(new))
    assert result.stdout.split() == ["a/a.ts", "b/b.ts"]


# --- the rules against the real repository ------------------------------------------------------
# The rules name files, folders and tests of this repository: these tests fail when the
# repository drifts from them (a renamed guard, a new coverage unit, a test that reads a file).

ROOT = SCRIPT.parent.parent


def _selector() -> ModuleType:
    spec = importlib.util.spec_from_file_location("select_tests", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up while building Plan
    spec.loader.exec_module(module)
    return module


selector = _selector()


def _selected(test: str, changed: str) -> bool:
    plan = selector.plan([changed], ROOT)
    if changed.startswith("web/"):
        return bool(plan.web == "all" or test.removeprefix("web/") in plan.web_targets)
    return plan.api == "all" or any(test == t or test.startswith(f"{t}/") for t in plan.api_tests)


def test_every_file_of_the_repository_has_a_rule() -> None:
    # An unknown file runs everything (fail safe); a file of a kind the repository keeps deserves
    # its own rule, so it runs only what it can break.
    tracked = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, env=CLEAN_ENV, check=True, capture_output=True
    ).stdout.decode()
    unknown = [p for p in tracked.split("\0") if p and selector.kind(p) == selector.EVERYTHING]
    assert unknown == []


def test_the_tests_the_rules_name_exist() -> None:
    named = {t for _, tests in selector.NAMED_TESTS for t in tests}
    every = (*selector.GUARDS, *selector.SELECTOR_TESTS, *named)
    missing = [t for t in every if not (ROOT / t).is_file()]
    assert missing == []


def test_the_web_units_are_the_coverage_units_of_vitest() -> None:
    config = (ROOT / "web/vitest.config.ts").read_text(encoding="utf-8")
    block = re.search(r"const units = \[(.*?)\];", config, re.DOTALL)
    assert block is not None
    shared = set(re.findall(r'"([^"]+)"', block.group(1)))
    assert "`src/features/${entry.name}/**`" in config  # one unit per feature folder
    assert {glob for _, glob in selector.WEB_UNITS} == shared | {"src/features/{0}/**"}


def _python_reads() -> list[tuple[str, str]]:
    """(test, file) for each `Path(__file__).resolve().parents[N] / "a" / "b"` in a test."""
    found: list[tuple[str, str]] = []
    for test in sorted((ROOT / "tests").rglob("*.py")):
        if "e2e" in test.parts:
            continue  # the gate does not run the e2e suites
        text = test.read_text(encoding="utf-8")
        for match in re.finditer(r"parents\[(\d)\]((?:\s*/\s*\"[^\"]+\")+)", text):
            folder = test.resolve().parents[int(match.group(1))]
            path = folder.joinpath(*re.findall(r'"([^"]+)"', match.group(2)))
            if path.is_file() and path.is_relative_to(ROOT):
                found.append((test.relative_to(ROOT).as_posix(), path.relative_to(ROOT).as_posix()))
    return found


def _web_reads() -> list[tuple[str, str]]:
    """(test, file) for each `readFileSync("x")` in a web test (vitest runs from web/)."""
    found: list[tuple[str, str]] = []
    for test in sorted((ROOT / "web/src").rglob("*.test.ts*")):
        for name in re.findall(r'readFileSync\(\s*"([^"]+)"', test.read_text(encoding="utf-8")):
            found.append((test.relative_to(ROOT).as_posix(), f"web/{name}"))
    return found


def _module_documents() -> list[tuple[str, str]]:
    """The permission catalogue test reads every module's CLAUDE.md through a glob."""
    documents = sorted((ROOT / "src/mi_conjunto").glob("*/CLAUDE.md"))
    return [(CATALOGUE_TEST, d.relative_to(ROOT).as_posix()) for d in documents]


def test_the_reads_are_found() -> None:
    # Guards the scan itself: if these patterns stop matching, the test below would pass empty.
    assert ("tests/conftest.py", "scripts/app-role-grants.sql") in _python_reads()
    assert (
        "web/src/components/appearance/AppearanceControls.test.tsx",
        "web/public/appearance-boot.js",
    ) in _web_reads()
    assert len(_module_documents()) > 1


@pytest.mark.parametrize(
    ("test", "file"),
    [*_python_reads(), *_web_reads(), *_module_documents()],
    ids=lambda value: str(value),
)
def test_a_change_to_a_file_a_test_reads_runs_that_test(test: str, file: str) -> None:
    assert _selected(test, file)
