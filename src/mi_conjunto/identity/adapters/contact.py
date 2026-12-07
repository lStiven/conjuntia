"""How other modules reach an account: its address, only while the account is active."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from mi_conjunto.identity.adapters.postgres import PostgresPlatformAdministrators
from mi_conjunto.identity.adapters.tables import AccountRow
from mi_conjunto.identity.domain.account import AccountId, Email


def active_account_email(session: Session, account_id: UUID) -> str | None:
    """The account's email, or `None` if it does not exist or is disabled."""
    return session.execute(
        select(AccountRow.email).where(
            AccountRow.id == account_id, AccountRow.disabled_at.is_(None)
        )
    ).scalar_one_or_none()


def account_id_for_email(session: Session, email: Email) -> AccountId | None:
    """The id of the active account with that address, or `None`."""
    found = session.execute(
        select(AccountRow.id).where(
            AccountRow.email == str(email), AccountRow.disabled_at.is_(None)
        )
    ).scalar_one_or_none()
    return None if found is None else AccountId(found)


def is_platform_administrator(session: Session, account_id: UUID, at: datetime) -> bool:
    """Whether the account holds an open platform-administrator grant at `at`."""
    return PostgresPlatformAdministrators(session).is_active(AccountId(account_id), at)
