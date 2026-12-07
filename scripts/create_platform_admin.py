"""Opens an account and makes it platform administrator: the way to get the first one.

Usage: just create-admin <email> "<full name>"

The password is asked for interactively, so it never ends up in the shell history.
If the email already has an account, it is only granted the role. Running it
twice changes nothing.

It connects as the owner role (POSTGRES_*), not the application role: it is an operator
tool run by hand and never serves requests. Explicit exception, to revisit in M8.
"""

from __future__ import annotations

import getpass
import sys

from mi_conjunto.database import create_db_engine, make_session_factory
from mi_conjunto.identity.adapters.argon2_hasher import Argon2PasswordHasher
from mi_conjunto.identity.adapters.postgres import (
    PostgresAccountRepository,
    PostgresPlatformAdministrators,
)
from mi_conjunto.identity.application.authenticate import GrantPlatformAdministrator
from mi_conjunto.identity.application.open_account import OpenAccount, OpenAccountCommand
from mi_conjunto.identity.domain.account import Email
from mi_conjunto.shared.api import DomainError, SystemClock


def ask_password() -> str:
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat it: "):
        raise SystemExit("The passwords do not match.")
    return password


def main(arguments: list[str]) -> int:
    if len(arguments) != 2:
        assert __doc__ is not None  # only `python -OO` strips docstrings
        print(__doc__.strip().splitlines()[2])
        return 2
    email, full_name = arguments
    clock = SystemClock()
    engine = create_db_engine()
    try:
        with make_session_factory(engine).begin() as session:
            accounts = PostgresAccountRepository(session)
            account = accounts.get_by_email(Email.parse(email))
            if account is None:
                command = OpenAccountCommand(email, full_name, ask_password())
                account = OpenAccount(accounts, Argon2PasswordHasher(), clock)(command)
                print(f"Account opened: {account.id}")
            else:
                print(f"{account.email} already has an account: {account.id}")
            administrators = PostgresPlatformAdministrators(session)
            GrantPlatformAdministrator(accounts, administrators, clock)(account.id)
    except DomainError as error:
        print(f"Not done: {error}")
        return 1
    finally:
        engine.dispose()
    print(f"{account.email} is a platform administrator.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
