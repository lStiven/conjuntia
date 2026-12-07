"""Tables of identity, in the `identity` schema. Rows, not the domain."""

from __future__ import annotations

from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    LargeBinary,
    MetaData,
    String,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mi_conjunto.identity.domain.account import EMAIL_MAX_LENGTH, FULL_NAME_MAX_LENGTH
from mi_conjunto.shared.api import NAMING_CONVENTION

SCHEMA: Final = "identity"
IP_MAX_LENGTH: Final = 45

metadata = MetaData(schema=SCHEMA, naming_convention=NAMING_CONVENTION)


class Base(DeclarativeBase):
    metadata = metadata


class AccountRow(Base):
    __tablename__ = "account"
    __table_args__ = (
        CheckConstraint("email = lower(btrim(email))", name="email_normalized"),
        CheckConstraint("full_name = btrim(full_name) AND full_name <> ''", name="name_not_blank"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(EMAIL_MAX_LENGTH), unique=True)
    full_name: Mapped[str] = mapped_column(String(FULL_NAME_MAX_LENGTH))
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlatformAdministratorRow(Base):
    """A grant with a validity period: revoking it closes valid_until, it is never deleted."""

    __tablename__ = "platform_administrator"
    __table_args__ = (
        CheckConstraint("valid_until IS NULL OR valid_until > valid_from", name="valid_period"),
        Index(
            "uq_platform_administrator_open_grant",
            "account_id",
            unique=True,
            postgresql_where=text("valid_until IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey(AccountRow.id))
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginAttemptRow(Base):
    """Failed logins only. The email is stored even when no account has it."""

    __tablename__ = "login_attempt"
    __table_args__ = (
        Index("ix_login_attempt_email_attempted_at", "email", "attempted_at"),
        Index("ix_login_attempt_ip_attempted_at", "ip", "attempted_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(String(EMAIL_MAX_LENGTH))
    ip: Mapped[str] = mapped_column(String(IP_MAX_LENGTH))
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RefreshTokenRow(Base):
    """One refresh token of a session (approved 2026-11-23). Only its SHA-256 hash is stored.

    Global like the account: no `community_id`. A token ends rotated, revoked or expired; a
    family is deleted 30 days after its 30-day limit (identity/CLAUDE.md). Tokens of one login
    share `family_id`, which is also the id of the first one: that row is the session's lock."""

    __tablename__ = "refresh_token"
    __table_args__ = (
        Index("ix_refresh_token_family_id", "family_id"),
        CheckConstraint("octet_length(token_hash) = 32", name="token_hash_is_sha256"),
        CheckConstraint(
            "issued_at < expires_at AND expires_at <= family_expires_at", name="valid_period"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    # Every token points at its family's first token (whose id is the family's): the database,
    # not only the code, guarantees the row every change of the session locks.
    family_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity.refresh_token.id", name="fk_refresh_token_family_id_refresh_token")
    )
    account_id: Mapped[UUID] = mapped_column(ForeignKey(AccountRow.id))
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    family_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InvitationRow(Base):
    """An invitation to open an account. The token that opens it is derived, never stored."""

    __tablename__ = "invitation"
    __table_args__ = (
        CheckConstraint("email = lower(btrim(email))", name="email_normalized"),
        CheckConstraint("full_name = btrim(full_name) AND full_name <> ''", name="name_not_blank"),
        CheckConstraint("expires_at > created_at", name="valid_period"),
        CheckConstraint(
            "NOT (used_at IS NOT NULL AND superseded_at IS NOT NULL)", name="used_xor_superseded"
        ),
        # One open invitation per address; a new one retires the previous one (superseded_at).
        Index(
            "uq_invitation_open_email",
            "email",
            unique=True,
            postgresql_where=text("used_at IS NULL AND superseded_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(EMAIL_MAX_LENGTH))
    full_name: Mapped[str] = mapped_column(String(FULL_NAME_MAX_LENGTH))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The community whose administrator invited (no foreign key across modules); NULL: platform.
    origin_community: Mapped[UUID | None]
