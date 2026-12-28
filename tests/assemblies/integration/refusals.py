"""How the assemblies tests read a 403 or a 409 of the module."""

from __future__ import annotations

from typing import Any


def refusal(answer: Any) -> tuple[int, str]:
    """The status and the reason code of a refusal, whose body is exactly
    `{detail: {reason, message}}` with a text for whoever reads the API."""
    body = answer.json()
    assert set(body) == {"detail"}, answer.text
    assert isinstance(body["detail"], dict), answer.text
    assert set(body["detail"]) == {"reason", "message"}, answer.text
    assert body["detail"]["message"], answer.text
    return answer.status_code, body["detail"]["reason"]
