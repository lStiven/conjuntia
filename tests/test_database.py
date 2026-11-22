"""Engines never print the parameters of a failed statement (approved 2026-11-22).

Limit: this hides SQLAlchemy's `[parameters: ...]` section only. PostgreSQL's own message can
still quote a value it could not use (an invalid cast, a check constraint's "Failing row
contains ..."), so a value that must never be logged must also never be sent where such an
error can quote it.
"""

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

SECRET = "invitation-token-3f9a7c"


@pytest.mark.parametrize("which", ["owner_engine", "engine", "worker_engine"])
def test_a_database_error_does_not_print_its_parameters(
    which: str, request: pytest.FixtureRequest
) -> None:
    engine: Engine = request.getfixturevalue(which)
    # The server's own message ("division by zero") quotes nothing: only SQLAlchemy could.
    with engine.connect() as connection, pytest.raises(DBAPIError) as caught:
        connection.execute(text("SELECT 1 / 0 WHERE :value IS NOT NULL"), {"value": SECRET})
    assert SECRET not in str(caught.value)
    assert "SQL parameters hidden" in str(caught.value)
