"""Erasing a visitor on request (M10.5, Ley 1581).

The visitor or the resident who invited them asks the administration, who executes it. Name,
document and its HMAC are cleared; the row stays (history is never hard-deleted) and the gate
log keeps only the opaque `visitor_ref`, so it is never edited. The visitor's active codes and
passes are voided in the same transaction: an anonymous credential must not keep working.
"""

from __future__ import annotations

from datetime import datetime
from typing import Final

from mi_conjunto.communities.api import CommunityId
from mi_conjunto.gatehouse.application.ports import (
    PassRepository,
    QrNotFound,
    QrRepository,
    VisitorErasure,
)
from mi_conjunto.gatehouse.domain.visit import VisitorId
from mi_conjunto.shared.api import Clock

ERASED_REASON: Final = "voided: the visitor was erased"


class ErasedVisitors:
    def __init__(
        self, visitors: VisitorErasure, qrs: QrRepository, passes: PassRepository, clock: Clock
    ) -> None:
        self._visitors = visitors
        self._qrs = qrs
        self._passes = passes
        self._clock = clock

    def erase(self, community_id: CommunityId, visitor_id: VisitorId) -> datetime:
        """Idempotent: erasing again answers the instant of the first time."""
        now = self._clock.now()
        erased_at = self._visitors.erase(community_id, visitor_id, now)
        if erased_at is None:
            raise QrNotFound("Visitor not found")
        self._qrs.void_of_visitor(community_id, visitor_id, now, ERASED_REASON)
        self._passes.void_of_visitor(community_id, visitor_id, now, ERASED_REASON)
        return erased_at
