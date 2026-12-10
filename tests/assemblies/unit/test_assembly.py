"""The notice of meeting rules (`domain/assembly.py`) and the convening use case with fakes."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from mi_conjunto.assemblies.application.convene import Assemblies
from mi_conjunto.assemblies.application.ports import NoRecipients
from mi_conjunto.assemblies.domain.assembly import (
    Assembly,
    AssemblyId,
    IdempotencyKeyReused,
    InvalidAssembly,
    clean_location,
    clean_title,
    convene,
    local_text,
    notice_texts,
)
from mi_conjunto.communities.api import CommunityId, CommunityRules, NoticeTooShort
from mi_conjunto.shared.api import ManualClock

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


def test_the_texts_name_the_title_the_time_the_place_and_the_notice() -> None:
    texts = notice_texts("Ordinaria 2027", "Salón comunal", NOW + timedelta(days=20), NOW)

    assert texts.subject == "Convocatoria a asamblea: Ordinaria 2027"
    assert "Salón comunal" in texts.body
    assert "20 días de anticipación" in texts.body
    assert texts.whatsapp.startswith("Asamblea: Ordinaria 2027.")
    assert "Salón comunal" in texts.whatsapp


class _Repository:
    def __init__(self) -> None:
        self.saved: list[Assembly] = []

    def add(self, assembly: Assembly) -> bool:
        if self.by_key(assembly.community_id, assembly.idempotency_key or "") is not None:
            return False
        self.saved.append(assembly)
        return True

    def by_key(self, community_id: CommunityId, key: str) -> Assembly | None:
        return next((a for a in self.saved if a.idempotency_key == key), None)

    def get(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly | None:
        return next((a for a in self.saved if a.id == assembly_id), None)

    def get_shared(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly | None:
        return self.get(community_id, assembly_id)

    def list(self, community_id: CommunityId, limit: int) -> Sequence[Assembly]:
        return self.saved[:limit]


class _Rules:
    def __call__(self, community_id: CommunityId) -> CommunityRules:
        return CommunityRules()


class _Notices:
    def __init__(self, audience: list[UUID]) -> None:
        self._audience = audience
        self.sent: list[tuple[Sequence[UUID], str]] = []

    def audience(self, community_id: CommunityId, at: datetime) -> list[UUID]:
        return self._audience

    def send(
        self, community_id: CommunityId, recipients: Sequence[UUID], subject: str, body: str
    ) -> None:
        self.sent.append((recipients, subject))


def _use(audience: list[UUID]) -> tuple[Assemblies, _Repository, _Notices]:
    repository, notices = _Repository(), _Notices(audience)
    return Assemblies(repository, _Rules(), notices, ManualClock(NOW)), repository, notices


def test_convening_saves_the_assembly_and_sends_the_notice_to_the_audience() -> None:
    owners = [uuid4(), uuid4()]
    use, repository, notices = _use(owners)

    convened = use.convene(
        COMMUNITY,
        uuid4(),
        idempotency_key="key-00000001",
        title="Ordinaria",
        location=None,
        scheduled_at=NOW + timedelta(days=16),
    )

    assembly = convened.assembly
    assert convened.created
    assert repository.saved == [assembly]
    assert notices.sent == [(owners, "Convocatoria a asamblea: Ordinaria")]
    assert assembly.whatsapp_text.startswith("Asamblea: Ordinaria.")


def test_nothing_is_saved_or_sent_when_the_notice_is_too_short_or_nobody_is_to_receive_it() -> None:
    use, repository, notices = _use([uuid4()])
    with pytest.raises(NoticeTooShort):
        use.convene(
            COMMUNITY,
            uuid4(),
            idempotency_key="key-00000001",
            title="X",
            location=None,
            scheduled_at=NOW + timedelta(days=3),
        )
    empty, empty_repository, empty_notices = _use([])
    with pytest.raises(NoRecipients):
        empty.convene(
            COMMUNITY,
            uuid4(),
            idempotency_key="key-00000001",
            title="X",
            location=None,
            scheduled_at=NOW + timedelta(days=16),
        )

    assert repository.saved == empty_repository.saved == []
    assert notices.sent == empty_notices.sent == []


def test_repeating_the_request_with_its_key_returns_the_assembly_and_sends_nothing_again() -> None:
    owners = [uuid4()]
    use, repository, notices = _use(owners)
    by = uuid4()
    asked = {"title": "Ordinaria", "location": None, "scheduled_at": NOW + timedelta(days=16)}

    first = use.convene(COMMUNITY, by, idempotency_key="key-00000001", **asked)
    again = use.convene(COMMUNITY, by, idempotency_key="key-00000001", **asked)

    assert (first.created, again.created) == (True, False)
    assert again.assembly == first.assembly
    assert len(repository.saved) == 1
    assert len(notices.sent) == 1


def test_a_repeat_is_answered_even_when_the_notice_period_has_since_run_out() -> None:
    use, _, notices = _use([uuid4()])
    by = uuid4()
    asked = {"title": "Ordinaria", "location": None, "scheduled_at": NOW + timedelta(days=16)}
    first = use.convene(COMMUNITY, by, idempotency_key="key-00000001", **asked)
    later = Assemblies(
        _RepositoryOf(first.assembly), _Rules(), notices, ManualClock(NOW + timedelta(days=10))
    )

    again = later.convene(COMMUNITY, by, idempotency_key="key-00000001", **asked)

    assert not again.created  # 6 days of notice would be refused now; the repeat is not a new one


def test_the_same_key_for_something_else_is_refused() -> None:
    use, repository, _ = _use([uuid4()])
    by = uuid4()
    when = NOW + timedelta(days=16)
    use.convene(
        COMMUNITY, by, idempotency_key="key-00000001", title="A", location=None, scheduled_at=when
    )

    for other in (
        {"title": "B", "location": None, "scheduled_at": when},
        {"title": "A", "location": "Salón", "scheduled_at": when},
        {"title": "A", "location": None, "scheduled_at": when + timedelta(days=1)},
    ):
        with pytest.raises(IdempotencyKeyReused):
            use.convene(COMMUNITY, by, idempotency_key="key-00000001", **other)
    with pytest.raises(IdempotencyKeyReused):  # another person's key
        use.convene(
            COMMUNITY,
            uuid4(),
            idempotency_key="key-00000001",
            title="A",
            location=None,
            scheduled_at=when,
        )
    assert len(repository.saved) == 1


class _RepositoryOf(_Repository):
    def __init__(self, existing: Assembly) -> None:
        super().__init__()
        self.saved.append(existing)
