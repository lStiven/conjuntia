"""The QR token, the keys and the rules of a visitor code (pure, no database)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from mi_conjunto.communities.api import CommunityId, UnitId
from mi_conjunto.gatehouse.domain.tokens import GatehouseKeys, QrTokens
from mi_conjunto.gatehouse.domain.visit import (
    Gate,
    GateId,
    InvalidGatehouseInput,
    QrId,
    QrStatus,
    Refusal,
    VisitorId,
    VisitQr,
    check_valid_on,
    clean_document,
    clean_name,
)

KEYS = GatehouseKeys.derive("k" * 40)
COMMUNITY = uuid4()


def test_a_token_names_its_code_and_only_in_its_community() -> None:
    tokens = QrTokens(KEYS)
    qr_id = uuid4()

    token = tokens.issue(COMMUNITY, qr_id)

    assert tokens.parse(COMMUNITY, token) == qr_id
    assert tokens.parse(uuid4(), token) is None
    assert QrTokens(GatehouseKeys.derive("z" * 40)).parse(COMMUNITY, token) is None


@pytest.mark.parametrize("token", ["", "abc", "!!!!", "A" * 43, "A" * 200])
def test_a_malformed_or_forged_token_is_none(token: str) -> None:
    assert QrTokens(KEYS).parse(COMMUNITY, token) is None


def test_the_three_keys_differ_and_hashes_are_stable_and_opaque() -> None:
    assert len({KEYS.qr, KEYS.document, KEYS.address}) == 3
    assert KEYS.hash_address("10.0.0.1") == KEYS.hash_address("10.0.0.1")
    assert KEYS.hash_address("10.0.0.1") != KEYS.hash_address("10.0.0.2")
    assert "10.0.0.1" not in KEYS.hash_address("10.0.0.1")
    assert KEYS.hash_document("123456") != KEYS.hash_address("123456")
    assert len(KEYS.hash_document("123456")) == 64


def test_names_and_documents_are_cleaned_and_bounded() -> None:
    assert clean_name("  Juan   Pérez ") == "Juan Pérez"
    assert clean_document(" ab1234 ") == "AB1234"
    for bad in ("", "   ", "x" * 101):
        with pytest.raises(InvalidGatehouseInput):
            clean_name(bad)
    for bad in ("123", "1" * 21, "12 34 5", "12-345", "ÁÉ1234"):
        with pytest.raises(InvalidGatehouseInput):
            clean_document(bad)


def test_the_day_is_today_to_seven_days_ahead() -> None:
    today = date(2026, 3, 1)
    check_valid_on(today, today)
    check_valid_on(today, today + timedelta(days=7))
    for bad in (today - timedelta(days=1), today + timedelta(days=8)):
        with pytest.raises(InvalidGatehouseInput):
            check_valid_on(today, bad)


def test_a_gate_needs_a_clean_name() -> None:
    Gate(GateId(uuid4()), CommunityId(uuid4()), "Main")
    for bad in ("", " x", "x" * 101):
        with pytest.raises(InvalidGatehouseInput):
            Gate(GateId(uuid4()), CommunityId(uuid4()), bad)


def a_qr(valid_on: date, status: QrStatus = QrStatus.ACTIVE) -> VisitQr:
    return VisitQr(
        id=QrId(uuid4()),
        community_id=CommunityId(COMMUNITY),
        unit_id=UnitId(uuid4()),
        visitor_id=VisitorId(uuid4()),
        issued_by=uuid4(),
        valid_on=valid_on,
        status=status,
        issued_at=datetime(2026, 3, 1, tzinfo=UTC),
    )


def test_a_code_is_valid_the_whole_local_day_and_not_a_minute_beyond() -> None:
    qr = a_qr(date(2026, 3, 2))
    midnight = datetime(2026, 3, 2, 5, tzinfo=UTC)  # 00:00 in Bogotá

    assert qr.refusal(midnight - timedelta(seconds=1)) is Refusal.NOT_YET
    assert qr.refusal(midnight) is None
    assert qr.refusal(midnight + timedelta(hours=24) - timedelta(seconds=1)) is None
    assert qr.refusal(midnight + timedelta(hours=24)) is Refusal.EXPIRED


def test_a_void_code_is_void_whatever_the_day() -> None:
    assert a_qr(date(2026, 3, 2), QrStatus.VOID).refusal(datetime(2026, 3, 9, tzinfo=UTC)) is (
        Refusal.VOID
    )


def test_no_derived_key_appears_in_a_repr() -> None:
    shown = repr(KEYS)

    assert KEYS.qr.hex() not in shown
    assert repr(KEYS.qr) not in shown
    assert "qr=" not in shown


@pytest.mark.parametrize("bad", ["Caja\x00", "Caja\x07", "Caja\x7f", "Caja\ud800"])
def test_a_name_or_description_with_a_control_character_is_refused(bad: str) -> None:
    from mi_conjunto.gatehouse.domain.visit import clean_description

    with pytest.raises(InvalidGatehouseInput):
        clean_description(bad)
    with pytest.raises(InvalidGatehouseInput):
        clean_name(bad)
