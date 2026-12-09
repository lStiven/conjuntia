"""Public interface of gatehouse: the only thing other modules may import.

- `GatehouseKeys`: the keys derived from `GATEHOUSE_SECRET`, built by the composition root.
- `SHIP_GATE_EVENT`, `gate_event_handler`, `DynamoDbGateLog`, `create_gate_log_table`: the job
  that moves the pending gate log to DynamoDB, and its store, wired by the composition root.
- `REQUEUE_STALE_EVENTS`, `RequeueStaleEventsHandler`: the recurring global job that queues the
  shipping job again for events still pending, wired by the composition root.
- `VoidWhatTheyIssued`: the reaction to `OwnerRemoved` and `TenancyEnded`, subscribed in
  `main.subscribe_reactions`.
"""

from mi_conjunto.gatehouse.adapters.dynamodb_gate_log import (
    DynamoDbGateLog,
    create_gate_log_table,
)
from mi_conjunto.gatehouse.adapters.postgres_repositories import PostgresGateEventRepository
from mi_conjunto.gatehouse.adapters.reactions import VoidWhatTheyIssued
from mi_conjunto.gatehouse.adapters.requeue_gate_events import (
    REQUEUE_STALE_EVENTS,
    RequeueStaleEventsHandler,
)
from mi_conjunto.gatehouse.adapters.ship_gate_event import ShipGateEventHandler
from mi_conjunto.gatehouse.application.gate_log import SHIP_GATE_EVENT, GateLogStore
from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys
from mi_conjunto.shared.api import Clock


def gate_event_handler(store: GateLogStore, clock: Clock) -> ShipGateEventHandler:
    """The `JobHandler` of `SHIP_GATE_EVENT`."""
    return ShipGateEventHandler(
        lambda session: PostgresGateEventRepository(session, clock), store, clock
    )


__all__ = [
    "REQUEUE_STALE_EVENTS",
    "SHIP_GATE_EVENT",
    "DynamoDbGateLog",
    "GatehouseKeys",
    "RequeueStaleEventsHandler",
    "VoidWhatTheyIssued",
    "create_gate_log_table",
    "gate_event_handler",
]
