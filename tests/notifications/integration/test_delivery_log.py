"""The delivery log on DynamoDB Local: both questions are answered by key, never by scanning."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import uuid4

from mi_conjunto.notifications.adapters.dynamodb_delivery_log import (
    BY_RECIPIENT,
    TTL_ATTRIBUTE,
    DynamoDbDeliveryLog,
)
from mi_conjunto.notifications.domain.notification import Channel, Delivery, DeliveryResult
from mi_conjunto.shared.api import ManualClock

if TYPE_CHECKING:
    from types_boto3_dynamodb.client import DynamoDBClient


def delivery(clock: ManualClock, **changes: object) -> Delivery:
    values: dict[str, object] = {
        "community_id": uuid4(),
        "notification_id": uuid4(),
        "account_id": uuid4(),
        "channel": Channel.EMAIL,
        "result": DeliveryResult.SENT,
        "at": clock.now(),
        "job_id": uuid4(),
    }
    values.update(changes)
    return Delivery(**values)  # type: ignore[arg-type]


def test_who_received_a_notification(delivery_log: DynamoDbDeliveryLog, clock: ManualClock) -> None:
    community, notification = uuid4(), uuid4()
    sent = delivery(clock, community_id=community, notification_id=notification)
    rejected = delivery(
        clock,
        community_id=community,
        notification_id=notification,
        result=DeliveryResult.REJECTED,
    )
    elsewhere = delivery(clock, notification_id=notification)  # same id, another community
    for item in (sent, rejected, elsewhere):
        delivery_log.record(item)

    found = delivery_log.of_notification(community, notification)
    assert sorted(found, key=lambda d: str(d.account_id)) == sorted(
        [sent, rejected], key=lambda d: str(d.account_id)
    )


def test_which_notifications_an_account_received_in_one_community_oldest_first(
    delivery_log: DynamoDbDeliveryLog, clock: ManualClock
) -> None:
    account, community = uuid4(), uuid4()
    first = delivery(clock, account_id=account, community_id=community)
    clock.advance(timedelta(minutes=1))
    second = delivery(clock, account_id=account, community_id=community)
    delivery_log.record(second)
    delivery_log.record(first)
    delivery_log.record(delivery(clock))  # someone else
    delivery_log.record(delivery(clock, account_id=account))  # the same account elsewhere

    assert delivery_log.received_by(community, account) == [first, second]


def test_recording_the_same_delivery_twice_keeps_one_item(
    delivery_log: DynamoDbDeliveryLog, clock: ManualClock
) -> None:
    item = delivery(clock)
    delivery_log.record(item)
    delivery_log.record(item)  # a retried attempt
    assert delivery_log.of_notification(item.community_id, item.notification_id) == [item]


def test_items_expire_after_90_days_and_hold_no_address(
    delivery_log: DynamoDbDeliveryLog, dynamodb: DynamoDBClient, clock: ManualClock
) -> None:
    item = delivery(clock)
    delivery_log.record(item)
    table = delivery_log._table
    ttl = dynamodb.describe_time_to_live(TableName=table)["TimeToLiveDescription"]
    assert ttl.get("AttributeName") == TTL_ATTRIBUTE
    [stored] = dynamodb.query(
        TableName=table,
        IndexName=BY_RECIPIENT,
        KeyConditionExpression="recipient = :r",
        ExpressionAttributeValues={":r": {"S": f"ACCOUNT#{item.account_id}"}},
    )["Items"]
    assert stored[TTL_ATTRIBUTE] == {"N": str(int((clock.now() + timedelta(days=90)).timestamp()))}
    assert not any("@" in str(value) for value in stored.values())
