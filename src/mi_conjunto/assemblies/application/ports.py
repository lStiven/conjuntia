"""What the assemblies use cases need from outside: ports, and the errors they add."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId
from mi_conjunto.communities.api import CommunityId, CommunityRules
from mi_conjunto.shared.api import DomainError


class AssemblyNotFound(DomainError):
    """No such assembly in this community."""


class NoRecipients(DomainError):
    """The community has no owner to send the notice to."""


class AssemblyRepository(Protocol):
    def add(self, assembly: Assembly) -> bool:
        """`False` when the community already has an assembly with this idempotency key (a
        simultaneous request won): nothing is written then."""
        ...

    def by_key(self, community_id: CommunityId, key: str) -> Assembly | None: ...

    def get(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly | None: ...

    def list(self, community_id: CommunityId, limit: int) -> Sequence[Assembly]:
        """Newest meeting first."""
        ...


class Rules(Protocol):
    def __call__(self, community_id: CommunityId) -> CommunityRules: ...


class Notices(Protocol):
    def audience(self, community_id: CommunityId, at: datetime) -> list[UUID]:
        """The persons the notice goes to, in unit order."""
        ...

    def send(
        self, community_id: CommunityId, recipients: Sequence[UUID], subject: str, body: str
    ) -> None:
        """Queue one email per recipient, in the caller's transaction."""
        ...
