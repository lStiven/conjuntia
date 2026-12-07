"""The delivery log in DynamoDB: what was sent to whom, through which channel and with what result.

Every question is a `Query` on a key, never a `Scan` (module CLAUDE.md):

- Who received a notification and who did not: partition `COMMUNITY#<c>#NOTIFICATION#<n>`,
  sort `ACCOUNT#<a>#<channel>`.
- Which notifications an account received (index `by_recipient`): partition `ACCOUNT#<a>`,
  sort `<at ISO>#<job id>`.

Until M8 the recipient is an account (approved 2026-11-22); people and units replace it then.
An item never holds the address or the text. Each one expires after 90 days (`expires_at`, the
table's TTL attribute). Writing the same delivery twice leaves one item: the key is the same.
DynamoDB has no row-level security: whoever reads the index `by_recipient` must filter by
community before answering.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Final
from uuid import UUID

from mi_conjunto.notifications.domain.notification import (
    Channel,
    Delivery,
    DeliveryResult,
    InvitationDelivery,
)

if TYPE_CHECKING:
    from types_boto3_dynamodb.client import DynamoDBClient
    from types_boto3_dynamodb.type_defs import AttributeValueTypeDef, QueryInputPaginateTypeDef

BY_RECIPIENT: Final = "by_recipient"
TTL_ATTRIBUTE: Final = "expires_at"


def _notification_key(community_id: UUID, notification_id: UUID) -> str:
    return f"COMMUNITY#{community_id}#NOTIFICATION#{notification_id}"


def _recipient_key(account_id: UUID) -> str:
    return f"ACCOUNT#{account_id}"


class DynamoDbDeliveryLog:
    def __init__(self, client: DynamoDBClient, table: str) -> None:
        self._client = client
        self._table = table

    @property
    def table(self) -> str:
        return self._table

    def record(self, delivery: Delivery) -> None:
        self._client.put_item(TableName=self._table, Item=_to_item(delivery))

    def record_invitation(self, delivery: InvitationDelivery) -> None:
        """One item per invitation email, under its own key. It has no `recipient` attribute,
        so the index `by_recipient` (a sparse one) never lists it."""
        self._client.put_item(
            TableName=self._table,
            Item={
                "pk": {"S": f"INVITATION#{delivery.invitation_id}"},
                "sk": {"S": f"EMAIL#{delivery.job_id}"},
                "invitation_id": {"S": str(delivery.invitation_id)},
                "channel": {"S": Channel.EMAIL.value},
                "result": {"S": delivery.result.value},
                "at": {"S": delivery.at.isoformat()},
                "job_id": {"S": str(delivery.job_id)},
                TTL_ATTRIBUTE: {"N": str(int(delivery.expires_at.timestamp()))},
            },
        )

    def of_invitation(self, invitation_id: UUID) -> list[InvitationDelivery]:
        """Every email attempt recorded for one invitation (a resend is another invitation)."""
        items: list[InvitationDelivery] = []
        paginator = self._client.get_paginator("query")
        for page in paginator.paginate(
            TableName=self._table,
            KeyConditionExpression="pk = :pk",
            ExpressionAttributeValues={":pk": {"S": f"INVITATION#{invitation_id}"}},
        ):
            for item in page.get("Items", []):
                items.append(
                    InvitationDelivery(
                        invitation_id=UUID(_text(item, "invitation_id")),
                        result=DeliveryResult(_text(item, "result")),
                        at=datetime.fromisoformat(_text(item, "at")),
                        job_id=UUID(_text(item, "job_id")),
                    )
                )
        return items

    def of_notification(self, community_id: UUID, notification_id: UUID) -> list[Delivery]:
        """Every delivery of one notification, by recipient and channel."""
        return list(
            self._query(
                {
                    "TableName": self._table,
                    "KeyConditionExpression": "pk = :pk",
                    "ExpressionAttributeValues": {
                        ":pk": {"S": _notification_key(community_id, notification_id)}
                    },
                }
            )
        )

    def received_by(self, community_id: UUID, account_id: UUID) -> list[Delivery]:
        """Every delivery to one account within one community, oldest first.

        The index spans communities and DynamoDB has no row-level security, so the community
        is a required filter here: no cross-community read without an approved decision."""
        return list(
            self._query(
                {
                    "TableName": self._table,
                    "IndexName": BY_RECIPIENT,
                    "KeyConditionExpression": "recipient = :r",
                    "FilterExpression": "community_id = :c",
                    "ExpressionAttributeValues": {
                        ":r": {"S": _recipient_key(account_id)},
                        ":c": {"S": str(community_id)},
                    },
                }
            )
        )

    def _query(self, request: QueryInputPaginateTypeDef) -> Iterator[Delivery]:
        paginator = self._client.get_paginator("query")
        for page in paginator.paginate(**request):
            for item in page.get("Items", []):
                yield _from_item(item)


def create_delivery_log_table(client: DynamoDBClient, table: str) -> None:
    """Create the table, its index and its TTL. For development and tests; production's table
    comes with the hosting (M15)."""
    client.create_table(
        TableName=table,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
            {"AttributeName": "recipient", "AttributeType": "S"},
            {"AttributeName": "sent", "AttributeType": "S"},
        ],
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": BY_RECIPIENT,
                "KeySchema": [
                    {"AttributeName": "recipient", "KeyType": "HASH"},
                    {"AttributeName": "sent", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )
    client.get_waiter("table_exists").wait(TableName=table)
    client.update_time_to_live(
        TableName=table,
        TimeToLiveSpecification={"Enabled": True, "AttributeName": TTL_ATTRIBUTE},
    )


def _to_item(delivery: Delivery) -> dict[str, AttributeValueTypeDef]:
    return {
        "pk": {"S": _notification_key(delivery.community_id, delivery.notification_id)},
        "sk": {"S": f"{_recipient_key(delivery.account_id)}#{delivery.channel.value}"},
        "recipient": {"S": _recipient_key(delivery.account_id)},
        "sent": {"S": f"{delivery.at.isoformat()}#{delivery.job_id}"},
        "community_id": {"S": str(delivery.community_id)},
        "notification_id": {"S": str(delivery.notification_id)},
        "account_id": {"S": str(delivery.account_id)},
        "channel": {"S": delivery.channel.value},
        "result": {"S": delivery.result.value},
        "at": {"S": delivery.at.isoformat()},
        "job_id": {"S": str(delivery.job_id)},
        TTL_ATTRIBUTE: {"N": str(int(delivery.expires_at.timestamp()))},
    }


def _text(item: Mapping[str, AttributeValueTypeDef], name: str) -> str:
    value = item[name].get("S")
    if value is None:
        raise ValueError(f"Delivery log item without {name}")
    return value


def _from_item(item: Mapping[str, AttributeValueTypeDef]) -> Delivery:
    def text(name: str) -> str:
        return _text(item, name)

    return Delivery(
        community_id=UUID(text("community_id")),
        notification_id=UUID(text("notification_id")),
        account_id=UUID(text("account_id")),
        channel=Channel(text("channel")),
        result=DeliveryResult(text("result")),
        at=datetime.fromisoformat(text("at")),
        job_id=UUID(text("job_id")),
    )
