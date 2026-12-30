"""The proxy code and who an owner may name with it (B2): the use cases over fakes that only store
rows. What PostgreSQL decides is in `integration/test_proxy_codes.py`."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import pytest

from mi_conjunto.assemblies.application.ports import (
    AssemblyNotFound,
    AssemblyRepository,
    Owners,
    People,
    ProxyRepository,
    UnitFacts,
)
from mi_conjunto.assemblies.application.proxies import HolderNotFound, NotAnOwner, Proxies
from mi_conjunto.assemblies.application.proxy_codes import ProxyCodes, draw_code
from mi_conjunto.assemblies.domain.assembly import Assembly, AssemblyId, AssemblyStatus
from mi_conjunto.assemblies.domain.proxy import (
    HolderCode,
    ProxiesClosed,
    Proxy,
    ProxyId,
    ProxyLimitReached,
    ProxyStatus,
    SelfProxy,
    owner_reads,
)
from mi_conjunto.assemblies.domain.proxy_code import ALPHABET, read_code
from mi_conjunto.communities.api import CommunityId, CommunityRules, UnitId
from mi_conjunto.shared.api import ManualClock

NOW = datetime(2027, 1, 20, 15, tzinfo=UTC)
COMMUNITY = CommunityId(uuid4())
MINE, THEIRS = UnitId(uuid4()), UnitId(uuid4())
OWNER, CO_OWNER, NEIGHBOUR, GONE = uuid4(), uuid4(), uuid4(), uuid4()


@pytest.mark.parametrize("typed", ["R4TN6HYP", "r4tn 6hyp", "  R4 TN\t6h yp\n"])
def test_a_code_is_read_without_caring_for_case_or_spaces(typed: str) -> None:
    assert read_code(typed) == "R4TN6HYP"


@pytest.mark.parametrize(
    "typed", ["", "R4TN6HY", "R4TN6HYPA", "R4TN6HY0", "R4TN-6HYP", "Ñ4TN6HYP", "R4TN6HYß"]
)
def test_what_cannot_be_a_code_is_none_never_an_error(typed: str) -> None:
    assert read_code(typed) is None


def test_a_drawn_code_can_be_read_back_and_is_not_repeated() -> None:
    drawn = {draw_code() for _ in range(200)}

    assert len(drawn) == 200
    assert {read_code(code) for code in drawn} == drawn
    assert set("".join(drawn)) == set(ALPHABET)  # every character is used


@dataclass
class World:
    """What PostgreSQL and the other modules hold, as the ports the use cases ask."""

    status: AssemblyStatus = AssemblyStatus.CONVENED
    held: int = 0  # proxies the holder already has
    codes: dict[str, UUID] = field(
        default_factory=lambda: {"R4TN6HYP": NEIGHBOUR, "AAAAAAAA": OWNER, "GGGGGGGG": GONE}
    )
    relations: set[tuple[UUID, UnitId]] = field(
        default_factory=lambda: {(OWNER, MINE), (CO_OWNER, MINE), (NEIGHBOUR, THEIRS)}
    )
    granted: list[Proxy] = field(default_factory=list)
    assembly_id: AssemblyId = field(default_factory=lambda: AssemblyId(uuid4()))

    # AssemblyRepository
    def get(self, community_id: CommunityId, assembly_id: AssemblyId) -> Assembly | None:
        if assembly_id != self.assembly_id:
            return None
        return Assembly(
            id=assembly_id,
            community_id=COMMUNITY,
            title="Ordinaria",
            location=None,
            scheduled_at=NOW,
            status=self.status,
            convened_by=uuid4(),
            created_at=NOW,
            notice_queued_at=NOW,
            whatsapp_text="",
        )

    get_shared = get

    # ProxyRepository
    def add(self, proxy: Proxy) -> bool:
        self.granted.append(proxy)
        return True

    def count_granted_to(self, *_: object) -> int:
        return self.held

    # ProxyCodeRepository
    def person_with(self, community_id: CommunityId, code: str) -> UUID | None:
        return self.codes.get(code)

    def spend(self, community_id: CommunityId, person_id: UUID, code: str, *, at: datetime) -> bool:
        return self.codes.pop(code, None) == person_id

    def code_of(self, community_id: CommunityId, person_id: UUID) -> str | None:
        return next((code for code, person in self.codes.items() if person == person_id), None)

    def save(self, community_id: CommunityId, person_id: UUID, code: str, *, at: datetime) -> bool:
        if self.codes.get(code, person_id) != person_id:
            return False
        self.codes = {c: p for c, p in self.codes.items() if p != person_id} | {code: person_id}
        return True

    # Owners and People: here every relation is an owner's, and everyone has an account.
    def is_owner(
        self, community_id: CommunityId, person_id: UUID, unit_id: UnitId, at: datetime
    ) -> bool:
        return (person_id, unit_id) in self.relations

    has_unit_access = is_owner

    def can_hold_proxy(self, community_id: CommunityId, person_id: UUID, at: datetime) -> bool:
        return any(person == person_id for person, _ in self.relations)

    def lock(self, community_id: CommunityId, person_id: UUID) -> bool:
        return True

    # UnitFacts
    def labels(self, *_: object) -> dict[UnitId, tuple[str, str]]:
        return {MINE: ("A", "101"), THEIRS: ("B", "202")}

    def names(self, *_: object) -> dict[UUID, str]:
        return {OWNER: "Olga", CO_OWNER: "Ciro", NEIGHBOUR: "Nora Vecina", GONE: "Gil"}

    def proxies(self) -> Proxies:
        return Proxies(
            cast(AssemblyRepository, self),
            cast(ProxyRepository, self),
            self,
            cast(Owners, self),
            cast(People, self),
            cast(UnitFacts, self),
            lambda community_id: CommunityRules(max_proxies_per_person=2),
            ManualClock(NOW),
        )

    def grant(self, holder: UUID | HolderCode) -> UUID:
        """Who ends up holding the proxy of `MINE` when its owner names `holder`."""
        named = self.proxies().grant(
            COMMUNITY,
            self.assembly_id,
            unit_id=MINE,
            grantor_person=OWNER,
            holder=holder,
            by_account=uuid4(),
        )
        assert [proxy.grantee_person for proxy in self.granted] == [named.proxy.grantee_person]
        return named.proxy.grantee_person

    def look_up(self, code: str, person: UUID = OWNER, *, owns: bool = True) -> str:
        return self.proxies().holder_name(
            COMMUNITY, self.assembly_id, HolderCode(code), person=person, owns_a_unit=owns
        )


def test_the_code_names_its_person_however_it_is_typed() -> None:
    assert World().look_up(" r4tn 6hyp ") == "Nora Vecina"
    assert World().grant(HolderCode("r4tn 6hyp")) == NEIGHBOUR


@pytest.mark.parametrize(
    "code",
    [
        "ZZZZZZZZ",  # nobody's
        "GGGGGGGG",  # of someone with no relation in force any more
        "not a code",
    ],
)
def test_a_code_that_names_no_resident_is_not_found_and_grants_nothing(code: str) -> None:
    world = World()

    with pytest.raises(HolderNotFound) as looked_up:
        world.look_up(code)
    with pytest.raises(HolderNotFound) as granted:
        world.grant(HolderCode(code))

    assert world.granted == []
    # The same answer whatever the cause, and without what was typed.
    assert str(looked_up.value) == str(granted.value) == str(HolderNotFound())
    assert code not in str(looked_up.value)


def test_a_code_is_spent_by_the_proxy_it_gives_and_not_by_looking_it_up() -> None:
    world = World()
    world.look_up("R4TN6HYP")
    world.grant(HolderCode("r4tn 6hyp"))

    with pytest.raises(HolderNotFound):
        world.grant(HolderCode("R4TN6HYP"))
    assert len(world.granted) == 1


def test_ones_own_code_is_wrong_input() -> None:
    with pytest.raises(SelfProxy):
        World().look_up("AAAAAAAA")
    with pytest.raises(SelfProxy):
        World().grant(HolderCode("AAAAAAAA"))


def test_an_id_names_only_someone_related_to_the_same_unit() -> None:
    assert World().grant(CO_OWNER) == CO_OWNER
    with pytest.raises(HolderNotFound):  # a real resident, whose code the owner does not have
        World().grant(NEIGHBOUR)
    with pytest.raises(SelfProxy):
        World().grant(OWNER)


def test_the_code_does_not_go_around_the_limit() -> None:
    with pytest.raises(ProxyLimitReached):
        World(held=2).grant(HolderCode("R4TN6HYP"))


def test_a_code_is_looked_up_only_by_an_owner_and_while_proxies_are_granted() -> None:
    world = World()
    with pytest.raises(NotAnOwner):
        world.look_up("R4TN6HYP", uuid4(), owns=False)
    for status in (AssemblyStatus.OPEN, AssemblyStatus.CLOSED, AssemblyStatus.CANCELLED):
        with pytest.raises(ProxiesClosed):
            World(status=status).look_up("R4TN6HYP")
    world.assembly_id, asked = AssemblyId(uuid4()), world.proxies()
    with pytest.raises(AssemblyNotFound):
        asked.holder_name(
            COMMUNITY,
            AssemblyId(uuid4()),
            HolderCode("R4TN6HYP"),
            person=OWNER,
            owns_a_unit=True,
        )


def test_changing_the_code_draws_again_when_someone_else_has_it() -> None:
    world = World()
    drawn = iter(["R4TN6HYP", "AAAAAAAA", "NNNNNNNN"])
    codes = ProxyCodes(world, ManualClock(NOW), lambda: next(drawn))

    assert codes.of(COMMUNITY, CO_OWNER) is None
    assert codes.change(COMMUNITY, CO_OWNER) == "NNNNNNNN"

    assert codes.of(COMMUNITY, CO_OWNER) == "NNNNNNNN"
    assert world.codes["R4TN6HYP"] == NEIGHBOUR  # nobody lost theirs


@pytest.mark.parametrize(
    ("granted", "status", "assembly", "reads"),
    [
        (timedelta(0), ProxyStatus.REVOKED, AssemblyStatus.CLOSED, True),  # theirs, whatever state
        (timedelta(microseconds=-1), ProxyStatus.REVOKED, AssemblyStatus.CONVENED, False),
        (timedelta(microseconds=-1), ProxyStatus.VOID, AssemblyStatus.CONVENED, False),
        # A co-owner gave it before they bought: it stands for their unit too.
        (timedelta(days=-1), ProxyStatus.GRANTED, AssemblyStatus.CONVENED, True),
        (timedelta(days=-1), ProxyStatus.GRANTED, AssemblyStatus.OPEN, True),
        # A proxy keeps `granted` for ever once its assembly ends: it is only history.
        (timedelta(days=-1), ProxyStatus.GRANTED, AssemblyStatus.CLOSED, False),
        (timedelta(days=-1), ProxyStatus.GRANTED, AssemblyStatus.CANCELLED, False),
    ],
)
def test_an_owner_reads_the_proxies_since_they_own_the_unit_and_the_ones_in_force(
    granted: timedelta, status: ProxyStatus, assembly: AssemblyStatus, reads: bool
) -> None:
    proxy = Proxy(
        id=ProxyId(uuid4()),
        community_id=COMMUNITY,
        assembly_id=uuid4(),
        unit_id=MINE,
        grantor_person=GONE,
        grantee_person=NEIGHBOUR,
        status=status,
        granted_at=NOW + granted,
        granted_by=uuid4(),
    )

    assert owner_reads(proxy, assembly, since=NOW) is reads
