"""Tables of shared, in its own Postgres schema: the job queue.

`job` is community-scoped, so it carries row-level security like any business table. The
job worker role claims due jobs of every community through a few columns only (see the
migration and `shared/CLAUDE.md`); `kind` and `payload` are read by the application role,
inside the job's community.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Final
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, MetaData, SmallInteger, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mi_conjunto.shared.adapters.naming import NAMING_CONVENTION
from mi_conjunto.shared.domain.jobs import ERROR_MAX_LENGTH

SCHEMA: Final = "shared"
KIND_MAX_LENGTH: Final = 100

metadata = MetaData(schema=SCHEMA, naming_convention=NAMING_CONVENTION)


class JobStatus(StrEnum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"


class Base(DeclarativeBase):
    metadata = metadata


class JobRow(Base):
    __tablename__ = "job"
    __table_args__ = (
        CheckConstraint("kind = btrim(kind) AND kind <> ''", name="kind_not_blank"),
        CheckConstraint("status IN ('pending', 'done', 'failed')", name="status_known"),
        CheckConstraint("attempts >= 0", name="attempts_not_negative"),
        CheckConstraint(
            "(status = 'pending') = (finished_at IS NULL)", name="finished_iff_not_pending"
        ),
        # The worker's claim: due pending jobs in order of time.
        Index("ix_job_pending_run_after", "run_after", postgresql_where=text("status = 'pending'")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    community_id: Mapped[UUID | None]  # NULL: a global job, visible only outside a community
    kind: Mapped[str] = mapped_column(String(KIND_MAX_LENGTH))
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(10))
    attempts: Mapped[int] = mapped_column(SmallInteger)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(ERROR_MAX_LENGTH))
