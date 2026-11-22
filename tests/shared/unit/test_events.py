"""Internal events: the publisher does not know who reacts; reactions share its session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast
from unittest.mock import sentinel

import pytest
from sqlalchemy.orm import Session

from mi_conjunto.shared.adapters.events import EventBus


@dataclass(frozen=True)
class OwnerRemoved:
    person: str


@dataclass(frozen=True)
class SpecialOwnerRemoved(OwnerRemoved):
    pass


@dataclass(frozen=True)
class Other:
    pass


SESSION = cast(Session, sentinel.session)


def test_every_subscriber_reacts_in_order_with_the_publishers_session() -> None:
    bus = EventBus()
    seen: list[tuple[str, Session, OwnerRemoved]] = []
    bus.subscribe(OwnerRemoved, lambda session, event: seen.append(("passes", session, event)))
    bus.subscribe(OwnerRemoved, lambda session, event: seen.append(("proxies", session, event)))
    event = OwnerRemoved("ana")
    bus.publisher(SESSION).publish(event)
    assert seen == [("passes", SESSION, event), ("proxies", SESSION, event)]


def test_only_subscribers_of_that_exact_type_react() -> None:
    bus = EventBus()
    seen: list[object] = []
    bus.subscribe(OwnerRemoved, lambda _, event: seen.append(event))
    bus.publisher(SESSION).publish(Other())
    bus.publisher(SESSION).publish(SpecialOwnerRemoved("ana"))
    assert seen == []


def test_publishing_with_no_subscriber_does_nothing() -> None:
    EventBus().publisher(SESSION).publish(Other())


def test_a_failing_reaction_reaches_the_publisher_so_the_transaction_rolls_back() -> None:
    bus = EventBus()

    def fails(_: Session, __: OwnerRemoved) -> None:
        raise RuntimeError("reaction failed")

    bus.subscribe(OwnerRemoved, fails)
    with pytest.raises(RuntimeError, match="reaction failed"):
        bus.publisher(SESSION).publish(OwnerRemoved("ana"))
