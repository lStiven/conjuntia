"""The gate log in DynamoDB (M10.3). Every question is a `Query` on a key, never a `Scan`.

One item per question, three per event, in one table:

- A unit's movements, newest first: `pk` is `COMMUNITY#<c>#UNIT#<u>`.
- Everything at one gate on one local day: `pk` is `COMMUNITY#<c>#GATE#<g>#<YYYY-MM-DD>`.
- A person's entries by document, only when one was typed: `pk` is `COMMUNITY#<c>#DOC#<hmac>`.

The sort key is `<occurred ISO>#<event id>` in all three. The community is in every key, so no
read crosses communities (DynamoDB has no row-level security). An item holds opaque ids and the
HMAC of a document, never a name or the document. Each item expires a year after the event
(`expires_at`, the table's TTL attribute). A put is conditional on the key being absent, so a
retry of the same event leaves the same items.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Final
from uuid import UUID

from botocore.exceptions import ClientError

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.domain.gate_log import EventKind, GateEvent, GateEventId, Via
from mi_conjunto.gatehouse.domain.visit import GateId
from mi_conjunto.shared.api import LOCAL_ZONE

if TYPE_CHECKING:
    from types_boto3_dynamodb.client import DynamoDBClient
    from types_boto3_dynamodb.type_defs import AttributeValueTypeDef

TTL_ATTRIBUTE: Final = "expires_at"
ALREADY_THERE: Final = "ConditionalCheckFailedException"


def unit_key(community_id: UUID, unit_id: UUID) -> str:
    return f"COMMUNITY#{community_id}#UNIT#{unit_id}"


def gate_key(community_id: UUID, gate_id: UUID, day: date) -> str:
    return f"COMMUNITY#{community_id}#GATE#{gate_id}#{day.isoformat()}"


def document_key(community_id: UUID, document_hmac: str) -> str:
    return f"COMMUNITY#{community_id}#DOC#{document_hmac}"


def _sort_key(event: GateEvent) -> str:
    return f"{event.occurred_at.astimezone(UTC).isoformat()}#{event.id}"


class DynamoDbGateLog:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    def put(self, event: GateEvent) -> None:
        local_day = event.occurred_at.astimezone(LOCAL_ZONE).date()
        keys = [
            unit_key(event.community_id, event.unit_id),
            gate_key(event.community_id, event.gate_id, local_day),
        ]
        if event.document_hmac is not None:
            keys.append(document_key(event.community_id, event.document_hmac))
        for pk in keys:
            try:
                self._client.put_item(
                    TableName=self._table,
                    Item=_to_item(pk, event),
                    ConditionExpression="attribute_not_exists(pk)",
                )
            except ClientError as error:
                if error.response.get("Error", {}).get("Code") != ALREADY_THERE:
                    raise

    def of_unit(
        self,
        community_id: CommunityId,
        unit_id: UnitId,
        limit: int,
        since: datetime | None = None,
    ) -> Sequence[GateEvent]:
        return self._newest(unit_key(community_id, unit_id), limit, since)

    def of_gate(
        self, community_id: CommunityId, gate_id: GateId, day: date, limit: int
    ) -> Sequence[GateEvent]:
        return self._newest(gate_key(community_id, gate_id, day), limit)

    def of_document(
        self, community_id: CommunityId, document_hmac: str, limit: int
    ) -> Sequence[GateEvent]:
        return self._newest(document_key(community_id, document_hmac), limit)

    def _newest(self, pk: str, limit: int, since: datetime | None = None) -> list[GateEvent]:
        values: dict[str, AttributeValueTypeDef] = {":pk": {"S": pk}}
        condition = "pk = :pk"
        if since is not None:
            # The sort key starts with the UTC instant, so this is a range on the key itself.
            condition += " AND sk >= :since"
            values[":since"] = {"S": since.astimezone(UTC).isoformat()}
        response = self._client.query(
            TableName=self._table,
            KeyConditionExpression=condition,
            ExpressionAttributeValues=values,
            ScanIndexForward=False,
            Limit=limit,
        )
        return [_from_item(item) for item in response.get("Items", [])]


def create_gate_log_table(client: DynamoDBClient, table: str) -> None:
    """Create the table and its TTL. For development and tests; production's table comes with
    the hosting (M15)."""
    client.create_table(
        TableName=table,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
        ],
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
    )
    client.get_waiter("table_exists").wait(TableName=table)
    client.update_time_to_live(
        TableName=table,
        TimeToLiveSpecification={"Enabled": True, "AttributeName": TTL_ATTRIBUTE},
    )


def _to_item(pk: str, event: GateEvent) -> dict[str, AttributeValueTypeDef]:
    item: dict[str, AttributeValueTypeDef] = {
        "pk": {"S": pk},
        "sk": {"S": _sort_key(event)},
        "event_id": {"S": str(event.id)},
        "community_id": {"S": str(event.community_id)},
        "gate_id": {"S": str(event.gate_id)},
        "unit_id": {"S": str(event.unit_id)},
        "kind": {"S": event.kind.value},
        "via": {"S": event.via.value},
        "occurred_at": {"S": event.occurred_at.astimezone(UTC).isoformat()},
        TTL_ATTRIBUTE: {"N": str(int(event.expires_at.timestamp()))},
    }
    if event.visitor_ref is not None:
        item["visitor_ref"] = {"S": str(event.visitor_ref)}
    if event.document_hmac is not None:
        item["document_hmac"] = {"S": event.document_hmac}
    if event.authorised_by is not None:
        item["authorised_by"] = {"S": str(event.authorised_by)}
    return item


def _text(item: Mapping[str, AttributeValueTypeDef], name: str) -> str:
    value = item[name].get("S")
    if value is None:
        raise ValueError(f"Gate log item without {name}")
    return value


def _optional(item: Mapping[str, AttributeValueTypeDef], name: str) -> str | None:
    return item[name].get("S") if name in item else None


def _from_item(item: Mapping[str, AttributeValueTypeDef]) -> GateEvent:
    visitor_ref = _optional(item, "visitor_ref")
    authorised_by = _optional(item, "authorised_by")
    return GateEvent(
        id=GateEventId(UUID(_text(item, "event_id"))),
        community_id=CommunityId(UUID(_text(item, "community_id"))),
        gate_id=GateId(UUID(_text(item, "gate_id"))),
        kind=EventKind(_text(item, "kind")),
        via=Via(_text(item, "via")),
        unit_id=UnitId(UUID(_text(item, "unit_id"))),
        occurred_at=datetime.fromisoformat(_text(item, "occurred_at")),
        visitor_ref=None if visitor_ref is None else UUID(visitor_ref),
        document_hmac=_optional(item, "document_hmac"),
        authorised_by=None if authorised_by is None else UUID(authorised_by),
    )
