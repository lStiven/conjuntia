"""The seam that lets a module below `residents` ask for a community permission.

`communities` sits under `residents` and may not import it, yet its endpoints need the
permissions `residents` owns (M8.3). So a route declares `community_guard("units.manage")`, a
placeholder dependency that fails closed, and the composition root (`main.py`) wires the real
check behind every permission that was asked for, once all routers are included
(`wire_guards`). The guard answers a `Caller`: only what such a route needs to know.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Path
from fastapi.params import Depends as DependsMarker


@dataclass(frozen=True, slots=True)
class Caller:
    """Who calls a community route, once the guard let them in. A platform administrator
    holds every permission; audit rows record it."""

    account_id: UUID
    community_id: UUID
    is_platform: bool


type Guard = Callable[..., Caller]

_PLACEHOLDERS: dict[str | None, Guard] = {}


def _placeholder(permission: str | None) -> Guard:
    def unwired(community_id: Annotated[UUID, Path()]) -> Caller:
        # `community_id` keeps the path parameter in the OpenAPI contract.
        raise RuntimeError(f"No community guard is wired for {permission!r}")

    return unwired


def community_guard(permission: str | None) -> DependsMarker:
    """`caller: Annotated[Caller, community_guard("units.manage")]`. `None`: any member."""
    guard = _PLACEHOLDERS.setdefault(permission, _placeholder(permission))
    marker: DependsMarker = Depends(guard)
    return marker


def wire_guards(app: FastAPI, factory: Callable[[str | None], Guard]) -> None:
    """Puts the real guard behind every placeholder declared so far (call after the routers
    are included)."""
    for permission, placeholder in _PLACEHOLDERS.items():
        app.dependency_overrides[placeholder] = factory(permission)
