"""Phase 3, S9-S11 and S16: hostile input against the real server: oversized and slow bodies,
malformed values, injection attempts and client-chosen ids. Never a 500, never a half write."""

from __future__ import annotations

import socket
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from httpx2 import Client
from sqlalchemy import text
from tests.e2e.conftest import Server
from tests.e2e.helpers import Community, Platform, expect, login, unique_nit, units_csv

Builder = Callable[..., Community]
Starter = Callable[..., AbstractContextManager[Server]]
CSV = {"Content-Type": "text/csv"}


def _units(server: Server, built: Community) -> int:
    with server.owner_engine.connect() as connection:
        count: int = connection.execute(
            text("SELECT count(*) FROM communities.unit WHERE community_id = :c"), {"c": built.id}
        ).scalar_one()
    return count


def _community(name: str) -> dict[str, Any]:
    return {"name": name, "nit": unique_nit(), "city": "Bogotá", "address": "Calle 1 # 2-3"}


def test_s9_bodies_over_the_limits_are_refused_and_write_nothing(
    api: Client, server: Server, platform: Platform, community: Builder
) -> None:
    built = community(units=1, owners=0)
    before = _units(server, built)
    units_url, headers = f"{built.base}/units", built.admin.headers

    big_json = api.post(
        "/communities",
        headers=platform.headers,
        json={**_community("Grande"), "address": "x" * (1024 * 1024 + 1)},
    )
    many_rows = units_csv([("Z", str(n), "0.000001") for n in range(5_001)])
    too_many = api.post(units_url, headers={**headers, **CSV}, content=many_rows)
    # One oversized field: a single record, so only the byte limit can refuse it.
    oversized = f"tower,number,coefficient\n{'Y' * 2_097_152},1,1\n".encode()
    assert len(oversized) > 2_097_152
    too_big = api.post(units_url, headers={**headers, **CSV}, content=oversized)
    latin1 = api.post(
        units_url,
        headers={**headers, "Content-Type": "text/csv; charset=latin-1"},
        content="tower,number,coefficient\nÑ,1,1\n".encode("latin-1"),
    )

    assert big_json.status_code == 413, big_json.text
    assert too_many.status_code == 413, too_many.text
    assert too_big.status_code == 413, too_big.text
    assert latin1.status_code == 415, latin1.text
    assert _units(server, built) == before


def test_s9_a_body_that_arrives_too_slowly_is_408(
    platform_email: str, start_server: Starter
) -> None:
    # A server of its own with a 1-second read limit, so the test does not wait 30 seconds.
    with (
        start_server(BODY_READ_TIMEOUT_SECONDS="1") as slow,
        Client(base_url=slow.base_url, timeout=30) as api,
    ):
        token = expect(login(api, platform_email), 200).json()["access_token"]
        address = urlsplit(slow.base_url)
        with socket.create_connection((address.hostname, address.port), timeout=10) as raw:
            raw.sendall(
                (
                    "POST /communities HTTP/1.1\r\n"
                    f"Host: {address.netloc}\r\n"
                    f"Authorization: Bearer {token}\r\n"
                    "Content-Type: application/json\r\n"
                    "Content-Length: 200\r\n\r\n{"
                ).encode()
            )
            time.sleep(2)  # the stimulus itself: the rest of the body never comes in time
            answer = raw.recv(4096).decode("latin-1")

    assert answer.startswith("HTTP/1.1 408"), answer[:200]


def test_s10_malformed_values_are_422_never_500(api: Client, community: Builder) -> None:
    built = community(units=1, owners=0)
    unit = f"{built.base}/units/{built.units[0]}"
    headers = built.admin.headers

    answers = {
        "uuid in the path": api.get(f"{built.base}/units/not-a-uuid", headers=headers),
        "community id": api.get("/communities/123/units", headers=headers),
        "coefficient as a JSON number": api.patch(unit, headers=headers, json={"coefficient": 1}),
        "decimal comma": api.patch(unit, headers=headers, json={"coefficient": "0,5"}),
        "seven decimals": api.patch(unit, headers=headers, json={"coefficient": "0.1234567"}),
        "negative": api.patch(unit, headers=headers, json={"coefficient": "-1"}),
        "not JSON": api.patch(
            unit, headers={**headers, "Content-Type": "application/json"}, content=b"{nope"
        ),
        "limit as text": api.get(f"{unit}/movements?limit=1'", headers=headers),
    }

    assert {case: a.status_code for case, a in answers.items()} == dict.fromkeys(answers, 422)


def test_s10_spreadsheet_formulas_in_a_csv_are_stored_as_plain_text_or_refused(
    api: Client, community: Builder
) -> None:
    built = community(units=1, owners=0)

    loaded = api.post(
        f"{built.base}/units",
        headers={**built.admin.headers, **CSV},
        content=b'tower,number,coefficient\n=1+1,@SUM(A1),1\n"=HYPERLINK(""x"")",2,1\n',
    )

    assert loaded.status_code in (201, 422), loaded.text
    if loaded.status_code == 201:
        listed = expect(api.get(f"{built.base}/units", headers=built.admin.headers), 200).json()
        assert {(u["tower"], u["number"]) for u in listed} >= {
            ("=1+1", "@SUM(A1)"),
            ('=HYPERLINK("x")', "2"),
        }


def test_s11_quotes_semicolons_unicode_and_nul_are_kept_literally_or_refused(
    api: Client, server: Server, platform: Platform
) -> None:
    hostile = 'Torre\'; DROP TABLE communities.unit; -- Ñandú 🏢 "x" %00'

    created = expect(
        api.post("/communities", headers=platform.headers, json=_community(hostile)), 201
    )
    read = expect(api.get(f"/communities/{created.json()['id']}", headers=platform.headers), 200)
    nul = api.post("/communities", headers=platform.headers, json=_community("Torre\x00Nula"))
    quoted_path = api.get("/communities/'%20OR%201=1--/units", headers=platform.headers)

    assert read.json()["name"] == hostile
    assert nul.status_code == 422, nul.text
    assert quoted_path.status_code == 422
    with server.owner_engine.connect() as connection:  # the table is still there
        assert connection.execute(text("SELECT count(*) FROM communities.unit")).scalar_one() >= 0


def test_s16_ids_are_never_taken_from_the_client(
    api: Client, platform: Platform, community: Builder
) -> None:
    chosen = str(uuid4())
    created = api.post(
        "/communities", headers=platform.headers, json={**_community("Propia"), "id": chosen}
    )
    built = community(units=1, owners=0)
    patched = api.patch(
        f"{built.base}/units/{built.units[0]}",
        headers=built.admin.headers,
        json={"coefficient": "2", "id": chosen},
    )

    assert created.status_code in (201, 422), created.text
    if created.status_code == 201:
        assert created.json()["id"] != chosen
    assert patched.status_code in (200, 422), patched.text
    if patched.status_code == 200:
        assert patched.json()["unit"]["id"] == str(built.units[0])
