"""`just check-env` lists everything that is missing at once, never a value."""

import importlib
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from pydantic_settings import BaseSettings

from mi_conjunto import settings

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

COMPLETE = {
    "POSTGRES_USER": "owner",
    "POSTGRES_PASSWORD": "owner-password",
    "POSTGRES_DB": "mi",
    "APP_POSTGRES_USER": "app",
    "APP_POSTGRES_PASSWORD": "app-password",
    "WORKER_POSTGRES_USER": "worker",
    "WORKER_POSTGRES_PASSWORD": "worker-password",
    "JWT_SECRET": "j" * 32,
    "JOB_RUNNER_SECRET": "r" * 32,
    "INVITATION_SECRET": "i" * 32,
    "GATEHOUSE_SECRET": "g" * 32,
    "WEB_BASE_URL": "http://localhost:5173",
    "DYNAMODB_ENDPOINT_URL": "http://dynamodb:8000",
    "AWS_ACCESS_KEY_ID": "local",
    "AWS_SECRET_ACCESS_KEY": "local",
}


@pytest.fixture
def check_env(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(SCRIPTS)
    return importlib.import_module("check_env")


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """The dev container and CI define some of these: each test starts from none."""
    for group in vars(settings).values():
        if isinstance(group, type) and issubclass(group, BaseSettings):
            for name in group.model_fields:
                monkeypatch.delenv(name.upper(), raising=False)


type Problems = Callable[[dict[str, str]], list[str]]


@pytest.fixture
def problems(check_env: ModuleType, tmp_path: Path) -> Problems:
    def of(values: dict[str, str]) -> list[str]:
        env_file = tmp_path / "env"
        env_file.write_text("".join(f"{name}={value}\n" for name, value in values.items()))
        found: list[str] = check_env.settings_problems(env_file)
        return found

    return of


def test_a_complete_file_has_no_problem(problems: Problems) -> None:
    assert problems(COMPLETE) == []


def test_every_missing_variable_is_listed_at_once(problems: Problems) -> None:
    found = problems({})
    assert len(found) == len(COMPLETE)
    for name in COMPLETE:
        assert any(problem.startswith(f"{name} ") for problem in found), name


def test_only_what_is_missing_is_listed(problems: Problems) -> None:
    missing = {"APP_POSTGRES_PASSWORD", "JWT_SECRET", "INVITATION_SECRET", "GATEHOUSE_SECRET"}
    # An empty value counts as missing: the example file brings the secrets empty.
    found = problems(COMPLETE | dict.fromkeys(missing, ""))
    assert {problem.split()[0] for problem in found} == missing


def test_a_role_with_its_whole_url_needs_nothing_else(problems: Problems) -> None:
    values = {k: v for k, v in COMPLETE.items() if not k.startswith("WORKER_")}
    values["WORKER_DATABASE_URL"] = "postgres://worker:secret@postgres/mi"
    assert problems(values) == []


def test_an_invalid_value_is_explained_and_never_printed(problems: Problems) -> None:
    found = problems(COMPLETE | {"JWT_SECRET": "too-short", "WEB_BASE_URL": "not-an-origin/"})
    assert {problem.split()[0] for problem in found} == {"JWT_SECRET", "WEB_BASE_URL"}
    assert "too-short" not in str(found)
    assert "not-an-origin" not in str(found)


def test_the_command_prints_every_problem_and_fails(
    check_env: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(check_env, "settings_problems", lambda: ["A is missing", "B is missing"])
    assert check_env.main() == 1
    printed = capsys.readouterr().out
    assert "  - A is missing\n  - B is missing\n" in printed


def test_the_rules_between_variables_run_once_the_rest_is_fine(
    check_env: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(check_env, "settings_problems", list)
    for name, value in COMPLETE.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("JOB_RUNNER_SECRET", COMPLETE["JWT_SECRET"])
    assert check_env.main() == 1
    assert "JOB_RUNNER_SECRET must differ from JWT_SECRET." in capsys.readouterr().out
