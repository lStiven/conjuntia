"""How other modules reach an account: its address, only while the account is active."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from mi_conjunto.identity.adapters.tables import AccountRow


def active_account_email(session: Session, account_id: UUID) -> str | None:
    """The account's email, or `None` if it does not exist or is disabled."""
    return session.execute(
        select(AccountRow.email).where(
            AccountRow.id == account_id, AccountRow.disabled_at.is_(None)
        )
    ).scalar_one_or_none()
