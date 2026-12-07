"""Community context of a transaction, the input of row-level security (M4.2).

The setting `app.community_id` is transaction-local (`set_config(..., true)`, like
`SET LOCAL`): it vanishes at commit or rollback, so a pooled connection never
carries a community into another request. The id also lives in `session.info`;
the `after_begin` listener applies it again to every transaction the session
starts afterwards, so a mid-request `commit()` keeps the context. With no id the
setting is unset and the policies see no rows and allow no writes (fail closed).

Routes under `/communities/{community_id}/...` depend on `CommunityContext`
after authenticating (`CurrentAccountId`). It does not decide permissions (M8).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager, suppress
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Path
from sqlalchemy import Connection, event, text
from sqlalchemy.exc import DBAPIError, PendingRollbackError
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

from mi_conjunto.shared.adapters.web import DbSession

INFO_KEY = "community_id"
ACCOUNT_INFO_KEY = "account_id"
_SET_ACCOUNT = text("SELECT set_config('app.account_id', :account_id, true)")
_CLEAR_SETTING = text("SELECT set_config('app.community_id', '', true)")
_SET_CONTEXT = text("SELECT set_config('app.community_id', :community_id, true)")


def _apply(connection: Connection, community_id: UUID) -> None:
    connection.execute(_SET_CONTEXT, {"community_id": str(community_id)})


def set_community_context(session: Session, community_id: UUID) -> None:
    session.info[INFO_KEY] = community_id
    _apply(session.connection(), community_id)


def set_account_context(session: Session, account_id: UUID) -> None:
    """The caller's account, transaction-local like the community: the one input of the
    `by_account` policy of `residents.membership`, which lets an account find its communities
    before any community context exists."""
    session.info[ACCOUNT_INFO_KEY] = account_id
    session.connection().execute(_SET_ACCOUNT, {"account_id": str(account_id)})


def clear_account_context(session: Session) -> None:
    session.info.pop(ACCOUNT_INFO_KEY, None)


def clear_community_context(session: Session) -> None:
    """Forget the community; a transaction already open keeps its setting until it ends."""
    session.info.pop(INFO_KEY, None)


@contextmanager
def in_community(session: Session, community_id: UUID) -> Iterator[None]:
    """Run a block inside one community and leave none set behind, so a caller outside any
    community (an event reaction that walks the communities) can visit several in one
    transaction. The setting is overwritten, not nested: do not open it inside another."""
    set_community_context(session, community_id)
    try:
        yield
    finally:
        clear_community_context(session)
        # If the body's own database error aborted the transaction, the setting dies with its
        # rollback, and the caller must see that error, not this one.
        with suppress(DBAPIError, PendingRollbackError):
            session.connection().execute(_CLEAR_SETTING)


def install_community_context(factory: sessionmaker[Session]) -> None:
    @event.listens_for(factory, "after_begin")
    def _reapply(
        session: Session, _transaction: SessionTransaction, connection: Connection
    ) -> None:
        community_id = session.info.get(INFO_KEY)
        if community_id is not None:
            _apply(connection, community_id)
        account_id = session.info.get(ACCOUNT_INFO_KEY)
        if account_id is not None:
            connection.execute(_SET_ACCOUNT, {"account_id": str(account_id)})


def community_context(community_id: Annotated[UUID, Path()], session: DbSession) -> Iterator[UUID]:
    set_community_context(session, community_id)
    try:
        yield community_id
    finally:
        clear_community_context(session)


CommunityContext = Annotated[UUID, Depends(community_context)]
