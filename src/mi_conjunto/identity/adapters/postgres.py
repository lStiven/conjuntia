"""Postgres implementations of identity's repositories. They never commit."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import ColumnElement, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mi_conjunto.identity.adapters.tables import (
    AccountRow,
    InvitationRow,
    LoginAttemptRow,
    PlatformAdministratorRow,
)
from mi_conjunto.identity.domain.account import Account, AccountId, Email
from mi_conjunto.identity.domain.invitation import (
    Invitation,
    InvitationId,
    check_may_replace,
)
from mi_conjunto.identity.domain.login_policy import RecentFailures


def lock_address(session: Session, email: str) -> None:
    """Until the transaction ends, whoever works on this address takes turns: invitations to
    it, an activation that opens its account, and `residents` registering a person at it (so
    the person is linked by exactly one of the last two, never by neither)."""
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(email, 0))))


class PostgresAccountRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, account: Account) -> bool:
        statement = (
            insert(AccountRow)
            .values(
                id=account.id,
                email=str(account.email),
                full_name=account.full_name,
                password_hash=account.password_hash,
                created_at=account.created_at,
                disabled_at=account.disabled_at,
            )
            .on_conflict_do_nothing(index_elements=[AccountRow.email])
            .returning(AccountRow.id)
        )
        return self._session.execute(statement).scalar_one_or_none() is not None

    def get(self, account_id: AccountId) -> Account | None:
        row = self._session.get(AccountRow, account_id)
        return None if row is None else _to_account(row)

    def lock_address(self, email: Email) -> None:
        lock_address(self._session, str(email))

    def get_by_email(self, email: Email) -> Account | None:
        row = self._session.scalars(
            select(AccountRow).where(AccountRow.email == str(email))
        ).one_or_none()
        return None if row is None else _to_account(row)

    def update_password_hash(self, account_id: AccountId, password_hash: str) -> None:
        self._session.execute(
            update(AccountRow)
            .where(AccountRow.id == account_id)
            .values(password_hash=password_hash)
        )


class PostgresLoginAttempts:
    def __init__(self, session: Session) -> None:
        self._session = session

    def recent_failures(self, email: Email, ip: str, since: datetime) -> RecentFailures:
        recent = LoginAttemptRow.attempted_at >= since
        by_email, by_ip = self._session.execute(
            select(
                func.count().filter(LoginAttemptRow.email == str(email)),
                func.count().filter(LoginAttemptRow.ip == ip),
            ).where(recent, (LoginAttemptRow.email == str(email)) | (LoginAttemptRow.ip == ip))
        ).one()
        return RecentFailures(by_email=by_email, by_ip=by_ip)

    def record_failure(self, email: Email, ip: str, at: datetime) -> None:
        self._session.add(LoginAttemptRow(email=str(email), ip=ip, attempted_at=at))
        self._session.flush()

    def delete_before(self, instant: datetime) -> int:
        result = self._session.execute(
            delete(LoginAttemptRow).where(LoginAttemptRow.attempted_at < instant)
        )
        return result.rowcount  # type: ignore[attr-defined,no-any-return]  # CursorResult of a DML


class PostgresInvitations:
    def __init__(self, session: Session) -> None:
        self._session = session

    def replace_open(self, invitation: Invitation, at: datetime) -> None:
        email = str(invitation.email)
        # Invitations to one address take turns, so the retire-then-insert below never races
        # with another one (the partial unique index would also refuse a second open one).
        lock_address(self._session, email)
        self._refuse_if_held(invitation, at)
        self._session.execute(
            update(InvitationRow)
            .where(
                InvitationRow.email == email,
                InvitationRow.used_at.is_(None),
                InvitationRow.superseded_at.is_(None),
            )
            .values(superseded_at=at)
        )
        self._session.add(
            InvitationRow(
                id=invitation.id,
                email=email,
                full_name=invitation.full_name,
                created_at=invitation.created_at,
                expires_at=invitation.expires_at,
                origin_community=invitation.origin,
            )
        )
        self._session.flush()

    def _refuse_if_held(self, invitation: Invitation, at: datetime) -> None:
        row = self._session.scalars(
            select(InvitationRow).where(
                InvitationRow.email == str(invitation.email),
                InvitationRow.used_at.is_(None),
                InvitationRow.superseded_at.is_(None),
            )
        ).one_or_none()
        check_may_replace(None if row is None else _to_invitation(row), invitation, at)

    def consume(self, invitation_id: InvitationId, at: datetime) -> Invitation | None:
        row = self._session.execute(
            update(InvitationRow)
            .where(*_open(invitation_id, at))
            .values(used_at=at)
            .returning(InvitationRow)
        ).scalar_one_or_none()
        return None if row is None else _to_invitation(row)

    def get_open(self, invitation_id: InvitationId, at: datetime) -> Invitation | None:
        row = self._session.scalars(
            select(InvitationRow).where(*_open(invitation_id, at))
        ).one_or_none()
        return None if row is None else _to_invitation(row)


def _open(invitation_id: InvitationId, at: datetime) -> tuple[ColumnElement[bool], ...]:
    return (
        InvitationRow.id == invitation_id,
        InvitationRow.used_at.is_(None),
        InvitationRow.superseded_at.is_(None),
        InvitationRow.expires_at > at,
    )


def _to_invitation(row: InvitationRow) -> Invitation:
    return Invitation(
        id=InvitationId(row.id),
        email=Email(row.email),
        full_name=row.full_name,
        created_at=row.created_at.astimezone(UTC),
        expires_at=row.expires_at.astimezone(UTC),
        origin=row.origin_community,
    )


class PostgresPlatformAdministrators:
    def __init__(self, session: Session) -> None:
        self._session = session

    def grant(self, account_id: AccountId, at: datetime) -> bool:
        statement = (
            insert(PlatformAdministratorRow)
            .values(account_id=account_id, valid_from=at)
            .on_conflict_do_nothing(
                index_elements=[PlatformAdministratorRow.account_id],
                index_where=PlatformAdministratorRow.valid_until.is_(None),
            )
            .returning(PlatformAdministratorRow.id)
        )
        return self._session.execute(statement).scalar_one_or_none() is not None

    def is_active(self, account_id: AccountId, at: datetime) -> bool:
        row = PlatformAdministratorRow
        statement = select(
            select(row.id)
            .where(
                row.account_id == account_id,
                row.valid_from <= at,
                row.valid_until.is_(None) | (row.valid_until > at),
            )
            .exists()
        )
        return bool(self._session.scalar(statement))


def _to_account(row: AccountRow) -> Account:
    return Account(
        id=AccountId(row.id),
        email=Email(row.email),
        full_name=row.full_name,
        password_hash=row.password_hash,
        created_at=row.created_at.astimezone(UTC),
        disabled_at=None if row.disabled_at is None else row.disabled_at.astimezone(UTC),
    )
