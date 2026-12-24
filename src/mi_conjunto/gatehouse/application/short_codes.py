"""Short codes: giving each code and pass of a unit a different one, and finding which of them
was typed at the gate."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from uuid import UUID, uuid4

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.application.ports import (
    IssuedPasses,
    IssuedQrs,
    ShortCodeFailures,
    TooManyWrongCodes,
    UnitNotFound,
    Units,
)
from mi_conjunto.gatehouse.domain.short_code import WINDOW, ShortCodes
from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys, PassTokens, QrTokens
from mi_conjunto.shared.api import Clock


class UnitShortCodes:
    """The short codes of one unit's visitor codes and passes, in any state: a person leaves
    with an expired or void one too."""

    def __init__(
        self,
        qrs: IssuedQrs,
        passes: IssuedPasses,
        keys: GatehouseKeys,
        draw: Callable[[], UUID] = uuid4,
    ) -> None:
        self._qrs = qrs
        self._passes = passes
        self._codes = ShortCodes(keys)
        self._qr_tokens = QrTokens(keys)
        self._pass_tokens = PassTokens(keys)
        self._draw = draw

    def new_id(self, community_id: CommunityId, unit_id: UnitId) -> UUID:
        """An id whose short code no other code or pass of the unit has. The caller holds the
        unit's lock, so nobody else is choosing one."""
        ids = (
            *self._qrs.ids_of_unit(community_id, unit_id),
            *self._passes.ids_of_unit(community_id, unit_id),
        )
        taken = {self._codes.of(community_id, taken_id) for taken_id in ids}
        candidate = self._draw()
        while self._codes.of(community_id, candidate) in taken:
            candidate = self._draw()
        return candidate

    def token(self, community_id: CommunityId, unit_id: UnitId, short_code: str) -> str | None:
        """The token the short code stands for; `None` when it is not of this unit, or when
        more than one matches (never a guess between two visitors)."""
        found = list(self._matches(community_id, unit_id, short_code))
        return found[0] if len(found) == 1 else None

    def _matches(
        self, community_id: CommunityId, unit_id: UnitId, short_code: str
    ) -> Iterator[str]:
        for qr_id in self._qrs.ids_of_unit(community_id, unit_id):
            if self._codes.of(community_id, qr_id) == short_code:
                yield self._qr_tokens.issue(community_id, qr_id)
        for pass_id in self._passes.ids_of_unit(community_id, unit_id):
            if self._codes.of(community_id, pass_id) == short_code:
                yield self._pass_tokens.issue(community_id, pass_id)


@dataclass(frozen=True, slots=True)
class TypedCodes:
    """A short code typed at the gate. A miss is returned, not raised: the caller commits it
    before answering, or the limit would never fill."""

    _codes: UnitShortCodes
    _units: Units
    _failures: ShortCodeFailures
    _clock: Clock

    def token(
        self, community_id: CommunityId, unit_id: UnitId, account_id: UUID, short_code: str
    ) -> str | None:
        _, number = self._units.label(community_id, unit_id)
        if not number:
            raise UnitNotFound("Unit not found")
        # Turns until the commit, so the count includes every miss already decided:
        # simultaneous guesses cannot all read "no failures".
        self._failures.take_turn(community_id, unit_id, account_id)
        now = self._clock.now()
        recent = self._failures.recent(community_id, unit_id, account_id, now - WINDOW)
        if recent.blocked:
            raise TooManyWrongCodes(WINDOW)
        token = self._codes.token(community_id, unit_id, short_code)
        if token is None:
            self._failures.record(community_id, unit_id, account_id, now)
        return token
