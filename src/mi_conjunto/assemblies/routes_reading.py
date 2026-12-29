"""The reading rule of `application/reading.py`, wired for the routes that share it."""

from __future__ import annotations

from mi_conjunto.assemblies.adapters.postgres_repositories import (
    PostgresAssemblyRepository,
    PostgresProxyRepository,
    ResidentsOwners,
)
from mi_conjunto.assemblies.application.reading import Reader, Reading
from mi_conjunto.residents.api import Actor, Permission
from mi_conjunto.shared.api import AppClock, DbSession


def reader_of(actor: Actor) -> Reader:
    return Reader(
        person_id=actor.person_id,
        convenes=actor.has(Permission.EVENTS_CONVENE),
        related=bool(actor.relations),
        owned=frozenset(r.unit_id for r in actor.relations if actor.owns(r.unit_id)),
    )


def reading(session: DbSession, clock: AppClock) -> Reading:
    return Reading(
        PostgresAssemblyRepository(session),
        PostgresProxyRepository(session),
        ResidentsOwners(session),
        clock,
    )
