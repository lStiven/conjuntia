"""The job endpoint's own secret: `Authorization: Bearer <secret>`, nothing else passes."""

from __future__ import annotations

from typing import cast

import pytest
from pydantic import SecretStr

from mi_conjunto.shared.adapters.job_runner import JobRunner, _jitter
from mi_conjunto.shared.application.run_jobs import RunJobs

SECRET = "s" * 40
RUNNER = JobRunner(SecretStr(SECRET), cast(RunJobs, None))


def test_the_right_bearer_secret_is_accepted() -> None:
    assert RUNNER.authorizes(f"Bearer {SECRET}")


@pytest.mark.parametrize(
    "header",
    [None, "", SECRET, f"bearer {SECRET}", f"Bearer {SECRET}x", f"Bearer {SECRET[:-1]}", "Bearer "],
)
def test_anything_else_is_refused(header: str | None) -> None:
    assert not RUNNER.authorizes(header)


def test_the_jitter_draw_stays_within_bounds() -> None:
    assert all(-1 <= _jitter() <= 1 for _ in range(200))
