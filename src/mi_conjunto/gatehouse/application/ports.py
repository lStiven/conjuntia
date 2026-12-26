"""What the gatehouse use cases need from the outside (ports); adapters implement them."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Protocol
from uuid import UUID

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.domain.short_code import RecentFailures
from mi_conjunto.gatehouse.domain.visit import (
    Gate,
    GateId,
    Package,
    PackageId,
    PassId,
    PassView,
    QrId,
    QrView,
    TemporaryPass,
    VisitorId,
    VisitQr,
)
from mi_conjunto.shared.api import DomainError


class UnitNotFound(DomainError):
    """The unit does not exist in this community (or is not visible)."""


class GateNotFound(DomainError):
    pass


class QrNotFound(DomainError):
    """Unknown id, wrong unit, forged token: all look the same."""


class GateNameTaken(DomainError):
    pass


class TooManyActive(DomainError):
    """The unit already holds its cap of active codes."""


class RateLimited(DomainError):
    """Too many issued in the last hour by this person or from this address."""


class TooManyWrongCodes(DomainError):
    """Too many short codes with no match, for the unit or by the staff account."""

    def __init__(self, wait: timedelta) -> None:
        super().__init__("Too many wrong codes: wait before typing another")
        self.wait = wait


class NotAllowedToVoid(DomainError):
    pass


class PackageNotFound(DomainError):
    pass


class AlreadyDelivered(DomainError):
    """The package was already handed over (or a simultaneous delivery won)."""


class GateRepository(Protocol):
    def add(self, gate: Gate) -> bool:
        """`False` when the name is taken in this community."""
        ...

    def get(self, community_id: CommunityId, gate_id: GateId) -> Gate | None: ...

    def list(self, community_id: CommunityId) -> Sequence[Gate]: ...


class QrRepository(Protocol):
    def add(self, qr: VisitQr, visitor_name: str, issued_ip: str | None) -> None:
        """Writes the visitor and the code."""
        ...

    def get(self, community_id: CommunityId, qr_id: QrId) -> QrView | None: ...

    def list_for_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[QrView]: ...

    def count_active(self, community_id: CommunityId, unit_id: UnitId, today: date) -> int: ...

    def count_issued_by(
        self, community_id: CommunityId, person_id: UUID, since: datetime
    ) -> int: ...

    def count_issued_from(
        self, community_id: CommunityId, issued_ip: str, since: datetime
    ) -> int: ...

    def void(self, community_id: CommunityId, qr_id: QrId, at: datetime, reason: str) -> bool:
        """One conditional update: `False` when it was not active."""
        ...

    def claim_entry(
        self, community_id: CommunityId, qr_id: QrId, gate_id: GateId, at: datetime
    ) -> bool:
        """The one entry of this code: `False` when another already took it or the code is
        no longer active. Decided by the database, never by reading first."""
        ...

    def void_issued_by(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime, reason: str
    ) -> int:
        """Voids every active code this person issued for the unit; how many."""
        ...

    def void_of_visitor(
        self, community_id: CommunityId, visitor_id: VisitorId, at: datetime, reason: str
    ) -> int:
        """Voids every active code of one visitor; how many."""
        ...

    def has_entered(self, community_id: CommunityId, qr_id: QrId) -> bool:
        """Whether this code already let someone in (only then can they leave)."""
        ...

    def take_document(
        self, community_id: CommunityId, visitor_id: VisitorId, document: str, document_hmac: str
    ) -> None: ...

    def document_hmac_of(self, community_id: CommunityId, visitor_id: VisitorId) -> str | None:
        """The HMAC of the document the visitor gave at the gate, if any."""
        ...


class PassRepository(Protocol):
    def add(self, issued: TemporaryPass, visitor_name: str, issued_ip: str | None) -> None:
        """Writes the visitor and the pass."""
        ...

    def get(self, community_id: CommunityId, pass_id: PassId) -> PassView | None: ...

    def list_for_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[PassView]: ...

    def count_active(self, community_id: CommunityId, unit_id: UnitId, now: datetime) -> int:
        """Passes still `active` and not past their end."""
        ...

    def count_issued_by(
        self, community_id: CommunityId, person_id: UUID, since: datetime
    ) -> int: ...

    def count_issued_from(
        self, community_id: CommunityId, issued_ip: str, since: datetime
    ) -> int: ...

    def void_issued_by(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime, reason: str
    ) -> int:
        """Voids every active pass this person issued for the unit; how many."""
        ...

    def void_of_visitor(
        self, community_id: CommunityId, visitor_id: VisitorId, at: datetime, reason: str
    ) -> int:
        """Voids every active pass of one visitor; how many."""
        ...

    def void(self, community_id: CommunityId, pass_id: PassId, at: datetime, reason: str) -> bool:
        """One conditional update: `False` when it was not active."""
        ...

    def hold_active(self, community_id: CommunityId, pass_id: PassId) -> bool:
        """Share-locks the pass if it is still `active`, until the transaction ends: a void
        racing an entry waits for it, so the two are ordered. `False` when it is void."""
        ...

    def take_document(
        self, community_id: CommunityId, visitor_id: VisitorId, document: str, document_hmac: str
    ) -> None: ...

    def document_hmac_of(self, community_id: CommunityId, visitor_id: VisitorId) -> str | None:
        """The HMAC of the document the visitor gave at the gate, if any."""
        ...


class IssuedQrs(Protocol):
    def ids_of_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[QrId]:
        """Every visitor code ever issued for the unit, in any state."""
        ...


class IssuedPasses(Protocol):
    def ids_of_unit(self, community_id: CommunityId, unit_id: UnitId) -> Sequence[PassId]:
        """Every pass ever issued for the unit, in any state."""
        ...


class ShortCodeFailures(Protocol):
    """The short codes typed at the gate that matched nothing."""

    def take_turn(self, community_id: CommunityId, unit_id: UnitId, account_id: UUID) -> None:
        """Until the transaction ends, attempts by this account or at this unit take turns."""
        ...

    def recent(
        self, community_id: CommunityId, unit_id: UnitId, account_id: UUID, since: datetime
    ) -> RecentFailures: ...

    def record(
        self, community_id: CommunityId, unit_id: UnitId, account_id: UUID, at: datetime
    ) -> None: ...


class PackageRepository(Protocol):
    def add(self, package: Package) -> None: ...

    def get(self, community_id: CommunityId, package_id: PackageId) -> Package | None: ...

    def list_for_unit(
        self, community_id: CommunityId, unit_id: UnitId, limit: int, since: datetime | None = None
    ) -> Sequence[Package]:
        """Newest first; with `since`, only those received at or after it."""
        ...

    def list_pending(self, community_id: CommunityId, limit: int) -> Sequence[Package]:
        """Not yet delivered, oldest first: what the gate still holds."""
        ...

    def deliver(
        self,
        community_id: CommunityId,
        package_id: PackageId,
        person_id: UUID,
        by: UUID,
        at: datetime,
    ) -> bool:
        """One conditional update (`WHERE delivered_at IS NULL`): `False` when it was already
        delivered, so two simultaneous deliveries have one winner."""
        ...


class Notices(Protocol):
    def package_arrived(
        self, community_id: CommunityId, unit_id: UnitId, description: str, at: datetime
    ) -> None:
        """Queues one notification per owner and tenant of the unit, in the caller's
        transaction (never an external call)."""
        ...


class Units(Protocol):
    def lock(self, community_id: CommunityId, unit_id: UnitId) -> bool: ...

    def caps(self, community_id: CommunityId) -> tuple[int, int]:
        """`(max active visitor QR codes, max active passes)` of the community's rules."""
        ...

    def pass_days(self, community_id: CommunityId) -> int:
        """The community's rule `temporary_pass_days` (1 or 2)."""
        ...

    def label(self, community_id: CommunityId, unit_id: UnitId) -> tuple[str, str]: ...


class VisitorErasure(Protocol):
    def erase(
        self, community_id: CommunityId, visitor_id: VisitorId, at: datetime
    ) -> datetime | None:
        """Clears name, document and its HMAC and sets `erased_at` (the row stays). Returns
        when the visitor was erased: the first time `at`, the same instant on a repeat;
        `None` when there is no such visitor."""
        ...


class Visitors(Protocol):
    def add(
        self,
        community_id: CommunityId,
        visitor_id: VisitorId,
        name: str,
        document: str,
        document_hmac: str,
    ) -> None:
        """A visitor who came with no code: name and document typed at the gate."""
        ...


class Residency(Protocol):
    def is_titular(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool: ...

    def has_access(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool:
        """Any relation with the unit at `at`: owner, tenant or household."""
        ...
