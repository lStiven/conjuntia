"""`scripts/changed-areas.sh` decides which gates run, in pre-push and in CI alike."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "changed-areas.sh"

# Inside a git hook (the pre-push can run these tests) git exports GIT_DIR, GIT_INDEX_FILE and
# friends, pointing at the real repository: inherited, they would make every git command here
# act on it instead of the temporary one. Each subprocess gets the environment without them.
CLEAN_ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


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
    (tmp_path / "README.md").write_text("base\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def _areas(repo: Path, *changed: str) -> dict[str, str]:
    for name in changed:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("change\n")
    result = subprocess.run(
        [str(SCRIPT), "HEAD"], cwd=repo, env=CLEAN_ENV, check=True, capture_output=True, text=True
    )
    return dict(line.split("=") for line in result.stdout.splitlines())


def test_no_changes_run_nothing(repo: Path) -> None:
    assert _areas(repo) == {"api": "false", "web": "false"}


@pytest.mark.parametrize(
    "file",
    [
        "docs/guide.md",
        "src/mi_conjunto/residents/CLAUDE.md",
        ".claude/settings.json",
        ".githooks/pre-push",
        ".devcontainer/devcontainer.json",
        ".gitignore",
        ".env.example",
    ],
)
def test_documentation_and_tooling_config_run_nothing(repo: Path, file: str) -> None:
    assert _areas(repo, file) == {"api": "false", "web": "false"}


def test_only_web_runs_only_the_web_gate(repo: Path) -> None:
    assert _areas(repo, "web/src/App.tsx") == {"api": "false", "web": "true"}


@pytest.mark.parametrize(
    "file",
    [
        "src/mi_conjunto/residents/routes.py",
        "tests/test_app.py",
        "migrations/versions/x.py",
        "justfile",
        ".github/workflows/ci.yml",
        "something-unknown.xyz",
    ],
)
def test_backend_and_unknown_files_run_both_gates(repo: Path, file: str) -> None:
    assert _areas(repo, file) == {"api": "true", "web": "true"}


def test_the_contract_runs_both_gates(repo: Path) -> None:
    assert _areas(repo, "openapi.json") == {"api": "true", "web": "true"}


def test_a_mixed_change_runs_both_gates(repo: Path) -> None:
    assert _areas(repo, "README.md", "web/src/App.tsx", "src/mi_conjunto/x.py") == {
        "api": "true",
        "web": "true",
    }


def test_docs_next_to_web_changes_do_not_add_the_backend(repo: Path) -> None:
    assert _areas(repo, "docs/notes.md", "web/src/App.tsx") == {"api": "false", "web": "true"}


def test_a_committed_change_is_compared_with_the_base(repo: Path) -> None:
    _git(repo, "switch", "-q", "-c", "feature")
    (repo / "web").mkdir()
    (repo / "web" / "a.ts").write_text("x\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "web")
    result = subprocess.run(
        [str(SCRIPT), "HEAD~1"], cwd=repo, env=CLEAN_ENV, check=True, capture_output=True, text=True
    )
    assert result.stdout.splitlines() == ["api=false", "web=true"]
