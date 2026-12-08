"""The larger body limit of the CSV routes is kept by two regular expressions in `main.py`, away
from the routes. This test compares them with the contract: every route that takes `text/csv`
gets the CSV limit, and no other route does. A CSV route added or moved without touching the
regexes fails here instead of answering 413 to a file under the limit."""

from __future__ import annotations

from mi_conjunto.main import body_limit, create_app
from mi_conjunto.settings import RequestLimitSettings

COMMUNITY = "7b6f0f6e-4b0c-4c11-9a3e-1f1d6a0f7f00"
BODY_METHODS = ("post", "put", "patch")


def test_the_csv_limit_applies_exactly_to_the_routes_that_take_csv() -> None:
    limits = RequestLimitSettings()
    limit_for = body_limit(limits)
    paths = create_app().openapi()["paths"]
    csv_routes = 0

    for template, operations in paths.items():
        concrete = template.replace("{community_id}", COMMUNITY)
        for method, operation in operations.items():
            if method not in BODY_METHODS:
                continue
            takes_csv = "text/csv" in operation.get("requestBody", {}).get("content", {})
            expected = limits.units_csv_max_bytes if takes_csv else limits.json_body_max_bytes
            assert limit_for(method.upper(), concrete) == expected, f"{method.upper()} {template}"
            csv_routes += takes_csv

    assert csv_routes >= 4  # the units load and update, and the two outstanding-items files
