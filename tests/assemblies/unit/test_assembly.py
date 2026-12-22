"""The notice of meeting rules (`domain/assembly.py`) with no database.

Convening, the notice, its audience and the idempotency key are checked through the API
and PostgreSQL in tests/assemblies/integration.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from mi_conjunto.assemblies.domain.assembly import (
    AssemblyId,
    InvalidAssembly,
    clean_location,
    clean_title,
    convene,
    local_text,
)
from mi_conjunto.communities.api import CommunityId, CommunityRules

NOW = datetime(2026, 12, 9, 15, tzinfo=UTC)
COMMUNITY = CommunityId(uuid4())


def test_a_date_without_a_time_zone_is_refused() -> None:
    naive = datetime.fromisoformat("2027-01-01T10:00:00")
    with pytest.raises(InvalidAssembly):
        convene(
            assembly_id=AssemblyId(uuid4()),
            community_id=COMMUNITY,
            title="X",
            location=None,
            scheduled_at=naive,
            convened_by=uuid4(),
            idempotency_key="key-00000001",
            rules=CommunityRules(),
            now=NOW,
        )


def test_titles_and_places_are_cleaned_and_bounded() -> None:
    assert clean_title("  Asamblea   ordinaria ") == "Asamblea ordinaria"
    assert clean_location("   ") is None
    assert clean_location(None) is None
    for bad in ("", "   ", "x" * 201, "a\x00b"):
        with pytest.raises(InvalidAssembly):
            clean_title(bad)


def test_the_time_is_written_in_colombian_time() -> None:
    assert local_text(datetime(2026, 12, 25, 0, 30, tzinfo=UTC)) == (
        "24 de diciembre de 2026, 7:30 p. m."
    )
    assert local_text(datetime(2027, 1, 5, 17, 0, tzinfo=UTC)) == "5 de enero de 2027, 12:00 p. m."
    assert local_text(datetime(2027, 1, 5, 5, 5, tzinfo=UTC)) == "5 de enero de 2027, 12:05 a. m."
