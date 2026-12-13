"""`scripts/affected_modules.py` picks the backend modules the pre-push hook tests."""

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "affected_modules.py"

# A small tree with the real layout: `base` <- `middle` <- `top`, `alone` imports nothing,
# and `reader` uses `middle` only from its tests.
SOURCES = {
    "src/mi_conjunto/__init__.py": "",
    "src/mi_conjunto/main.py": "",
    "src/mi_conjunto/shared/__init__.py": "",
    "src/mi_conjunto/base/__init__.py": "from mi_conjunto.shared import api\n",
    "src/mi_conjunto/middle/__init__.py": "",
    "src/mi_conjunto/middle/application/use.py": "from mi_conjunto.base.api import thing\n",
    "src/mi_conjunto/top/__init__.py": "import mi_conjunto.middle.api\nfrom . import local\n",
    "src/mi_conjunto/alone/__init__.py": "",
    "src/mi_conjunto/reader/__init__.py": "",
    "tests/conftest.py": "",
    "tests/test_app.py": "",
    "tests/reader/unit/test_x.py": "from tests.middle.support import helper\n",
    "tests/middle/support.py": "",
}


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=repo,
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
        ["python", "-I", str(SCRIPT), *args],
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
    )


def _affected(repo: Path, *changed: str) -> str:
    for name in changed:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as file:
            file.write("# change\n")
    result = _run(repo, "HEAD")
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_no_change_affects_no_module(repo: Path) -> None:
    assert _affected(repo) == ""


def test_a_module_without_dependents_affects_only_itself(repo: Path) -> None:
    assert _affected(repo, "src/mi_conjunto/alone/__init__.py") == "alone"


def test_a_change_reaches_every_module_that_imports_it_even_indirectly(repo: Path) -> None:
    assert _affected(repo, "src/mi_conjunto/base/__init__.py") == "base middle reader top"


def test_imports_from_a_modules_tests_count_as_a_dependency(repo: Path) -> None:
    assert _affected(repo, "tests/middle/support.py") == "middle reader top"


def test_a_change_at_the_top_does_not_reach_the_modules_below(repo: Path) -> None:
    assert _affected(repo, "src/mi_conjunto/top/__init__.py") == "top"


def test_a_new_file_in_a_module_counts(repo: Path) -> None:
    assert _affected(repo, "src/mi_conjunto/alone/domain/new.py") == "alone"


@pytest.mark.parametrize(
    "file",
    [
        "src/mi_conjunto/shared/__init__.py",
        "src/mi_conjunto/main.py",
        "src/mi_conjunto/settings.py",
        "tests/conftest.py",
        "tests/e2e/api/test_x.py",
        "migrations/versions/x.py",
        "pyproject.toml",
        "uv.lock",
        "justfile",
        "scripts/x.py",
        ".github/workflows/ci.yml",
        "something-unknown.xyz",
    ],
)
def test_shared_wiring_and_unknown_files_affect_everything(repo: Path, file: str) -> None:
    assert _affected(repo, file) == "all"


@pytest.mark.parametrize(
    "file",
    ["tests/test_app.py", "openapi.json", "web/src/App.tsx", "docs/x.md", ".claude/x.json"],
)
def test_root_tests_contract_web_and_docs_affect_no_module(repo: Path, file: str) -> None:
    assert _affected(repo, file) == ""


def test_one_file_outside_the_modules_wins_over_module_files(repo: Path) -> None:
    assert _affected(repo, "src/mi_conjunto/alone/__init__.py", "pyproject.toml") == "all"


def test_a_committed_change_is_compared_with_the_base(repo: Path) -> None:
    _git(repo, "switch", "-q", "-c", "feature")
    (repo / "src/mi_conjunto/alone/__init__.py").write_text("x = 1\n")
    _git(repo, "commit", "-qam", "alone")
    result = _run(repo, "HEAD~1")
    assert result.stdout == "alone\n"


def test_a_file_moved_between_modules_affects_both(repo: Path) -> None:
    (repo / "src/mi_conjunto/alone/x.py").write_text("x = 1\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "x")
    _git(repo, "mv", "src/mi_conjunto/alone/x.py", "src/mi_conjunto/top/x.py")
    assert _affected(repo) == "alone top"


def test_a_deleted_file_affects_its_module(repo: Path) -> None:
    _git(repo, "rm", "-q", "tests/middle/support.py")
    assert _affected(repo) == "middle reader top"


def test_a_path_with_spaces_and_accents_is_read_whole(repo: Path) -> None:
    assert _affected(repo, "src/mi_conjunto/alone/día uno.py") == "alone"


def test_importing_a_module_from_the_package_counts(repo: Path) -> None:
    (repo / "tests/alone/unit/test_y.py").parent.mkdir(parents=True)
    (repo / "tests/alone/unit/test_y.py").write_text("from mi_conjunto import base\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "y")
    assert _affected(repo, "src/mi_conjunto/base/__init__.py") == "alone base middle reader top"


REACTION = """\
from mi_conjunto.alone.api import AloneHappened
from mi_conjunto.top.api import TopReaction

def subscribe_reactions(bus, clock):
    reaction = TopReaction(clock)
    bus.subscribe(AloneHappened, reaction.on_it)
"""
JOB = """\
from mi_conjunto.alone.api import ALONE_JOB
from mi_conjunto.top.api import TopHandler as Handler

def job_handlers(clock):
    return {ALONE_JOB: Handler(clock)}
"""


@pytest.mark.parametrize("main", [REACTION, JOB], ids=["reaction", "job"])
def test_a_module_depends_on_whoever_handles_its_events_or_jobs(repo: Path, main: str) -> None:
    (repo / "src/mi_conjunto/main.py").write_text(main)
    _git(repo, "commit", "-qam", "wiring")
    # `alone` imports nothing, but its tests run `top`'s reaction or handler through the app.
    assert _affected(repo, "src/mi_conjunto/top/__init__.py") == "alone top"


@pytest.mark.parametrize("main", [REACTION, JOB], ids=["reaction", "job"])
def test_handling_another_modules_events_adds_no_dependency_the_other_way(
    repo: Path, main: str
) -> None:
    (repo / "src/mi_conjunto/main.py").write_text(main)
    _git(repo, "commit", "-qam", "wiring")
    assert _affected(repo, "src/mi_conjunto/alone/__init__.py") == "alone"


def test_the_base_commit_is_required(repo: Path) -> None:
    assert _run(repo).returncode == 2
