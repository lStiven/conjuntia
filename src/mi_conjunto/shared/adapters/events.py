"""Internal events, dispatched in process and in the publisher's transaction.

The composition root (main.py) builds one `EventBus` at start-up, and each module subscribes
its reactions to the event types other modules export from their `api.py`. A use case gets
an `EventPublisher` bound to the request's session (`Events` dependency) and publishes facts
without knowing who reacts. Subscribers run synchronously, in subscription order, with the
same session: their writes commit or roll back with the fact. A reaction that can wait
enqueues a job (`enqueue_job`) in that same session instead of doing the work.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from mi_conjunto.shared.adapters.web import DbSession
from mi_conjunto.shared.domain.events import EventPublisher

type _Subscriber = Callable[[Session, object], None]


class EventBus:
    def __init__(self) -> None:
        self._subscribers: defaultdict[type, list[_Subscriber]] = defaultdict(list)

    def subscribe[E](self, event_type: type[E], reaction: Callable[[Session, E], None]) -> None:
        """Run `reaction` for every published event of exactly `event_type`."""

        def deliver(session: Session, event: object) -> None:
            if isinstance(event, event_type):
                reaction(session, event)

        self._subscribers[event_type].append(deliver)

    def publisher(self, session: Session) -> EventPublisher:
        return _BoundPublisher(self, session)

    def _dispatch(self, session: Session, event: object) -> None:
        for deliver in tuple(self._subscribers.get(type(event), ())):
            deliver(session, event)


class _BoundPublisher:
    def __init__(self, bus: EventBus, session: Session) -> None:
        self._bus = bus
        self._session = session

    def publish(self, event: object) -> None:
        self._bus._dispatch(self._session, event)


def event_publisher(request: Request, session: DbSession) -> EventPublisher:
    bus: EventBus = request.app.state.events
    return bus.publisher(session)


Events = Annotated[EventPublisher, Depends(event_publisher)]
