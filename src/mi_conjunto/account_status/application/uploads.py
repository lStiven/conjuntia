"""Idempotency of the CSV files: a file sent again with the same key answers the same and
changes nothing, so a retry after a lost answer never duplicates items.

The key is optional. A file that is rejected records nothing (its transaction is rolled back),
so the key stays free for the corrected file. Nothing commits here: the route does, once.
"""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from mi_conjunto.account_status.application.ports import (
    KeyReused,
    StoredUpload,
    UploadRepository,
)
from mi_conjunto.communities.api import CommunityId
from mi_conjunto.shared.api import Clock


class IdempotentUploads:
    def __init__(self, uploads: UploadRepository, clock: Clock) -> None:
        self._uploads = uploads
        self._clock = clock

    def run(
        self,
        community_id: CommunityId,
        key: str | None,
        kind: str,
        body_sha256: str,
        apply: Callable[[], dict[str, object]],
        *,
        by: UUID,
        by_platform: bool,
    ) -> tuple[dict[str, object], bool]:
        """The one order that makes a file apply once: wait for the key, replay if it was
        applied, otherwise apply and remember in the same transaction (the route commits after).
        Returns the answer and whether it is a replay. Without a key the file just applies."""
        if key is None:
            return apply(), False
        earlier = self.replay(community_id, key, kind, body_sha256)
        if earlier is not None:
            return earlier, True
        response = apply()
        self.remember(
            community_id, key, kind, body_sha256, response, by=by, by_platform=by_platform
        )
        return response, False

    def replay(
        self, community_id: CommunityId, key: str, kind: str, body_sha256: str
    ) -> dict[str, object] | None:
        """The answer given the first time, when this key was already applied to this very
        file; `None` when the key is new. Waits for a request holding the key right now."""
        self._uploads.lock(community_id, key)
        found = self._uploads.find(community_id, key)
        if found is None:
            return None
        if (found.kind, found.body_sha256) != (kind, body_sha256):
            raise KeyReused("This key was used for a different file")
        return found.response

    def remember(
        self,
        community_id: CommunityId,
        key: str,
        kind: str,
        body_sha256: str,
        response: dict[str, object],
        *,
        by: UUID,
        by_platform: bool,
    ) -> None:
        self._uploads.add(
            community_id,
            key,
            StoredUpload(kind, body_sha256, response),
            by=by,
            by_platform=by_platform,
            at=self._clock.now(),
        )
