"""Creates the delivery log table of notifications in DynamoDB, with its index and its TTL.

Usage: just delivery-log-table

For development (DynamoDB Local, `DYNAMODB_ENDPOINT_URL`); production's table comes with the
hosting (M15). It refuses to run without an endpoint, so it never touches real AWS by mistake.
Running it twice changes nothing.
"""

from __future__ import annotations

import sys

from mi_conjunto.database import create_dynamodb_client
from mi_conjunto.notifications.adapters.dynamodb_delivery_log import create_delivery_log_table
from mi_conjunto.settings import NotificationSettings


def main() -> int:
    settings = NotificationSettings()
    if settings.dynamodb_endpoint_url is None:
        print("Set DYNAMODB_ENDPOINT_URL (DynamoDB Local); this script never touches real AWS.")
        return 2
    client = create_dynamodb_client(settings)
    if settings.delivery_log_table in client.list_tables()["TableNames"]:
        print(f"{settings.delivery_log_table} already exists.")
        return 0
    create_delivery_log_table(client, settings.delivery_log_table)
    print(f"{settings.delivery_log_table} created.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
