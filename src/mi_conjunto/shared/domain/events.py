"""The port a use case publishes internal events through.

The publisher does not know who reacts. Every subscriber runs synchronously, inside the
transaction of the fact: a reaction that must be consistent now does its work there, and one
that can wait enqueues a job in that same transaction. If a subscriber raises, the whole
transaction rolls back, fact included.
"""

from __future__ import annotations

from typing import Protocol


class EventPublisher(Protocol):
    def publish(self, event: object) -> None: ...
