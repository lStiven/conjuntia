"""Every refusal of the module says why with a reason code (B9)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator

import pytest

from mi_conjunto.assemblies import (
    routes,
    routes_minutes,
    routes_proxies,
    routes_proxy_code,
    routes_questions,
)
from mi_conjunto.assemblies.domain.refusal import AssemblyReason, Refusal
from mi_conjunto.assemblies.routes_errors import FORBIDDEN, INVALID, NOT_FOUND
from mi_conjunto.shared.api import DomainError

ROUTES = (  # import every refusal
    routes,
    routes_minutes,
    routes_proxies,
    routes_proxy_code,
    routes_questions,
)

# The only causes that several classes give: to whoever reads the screen they are the same one.
SHARED = {
    AssemblyReason.NOT_YOUR_UNIT: {"NotAnOwner", "NotTheOwner", "NotYourUnit"},
    AssemblyReason.ASSEMBLY_NOT_OPEN: {"AssemblyNotOpen", "NotOpen"},
    AssemblyReason.QUESTION_NOT_OPEN: {"NotOpen", "QuestionClosed"},
}


def _leaves(parent: type[DomainError]) -> Iterator[type[DomainError]]:
    """The classes that are raised: the ones nothing else derives from."""
    for child in parent.__subclasses__():
        if child.__subclasses__():
            yield from _leaves(child)
        elif child.__module__.startswith("mi_conjunto.assemblies."):
            yield child


REFUSALS = [leaf for leaf in _leaves(Refusal) if issubclass(leaf, Refusal)]


@pytest.mark.parametrize("refused", REFUSALS, ids=lambda c: f"{c.__module__}.{c.__name__}")
def test_every_refusal_class_has_a_reason(refused: type[Refusal]) -> None:
    assert isinstance(getattr(refused, "reason", None), AssemblyReason)


def test_every_reason_is_given_and_two_causes_never_share_one() -> None:
    names: dict[AssemblyReason, set[str]] = defaultdict(set)
    for refused in REFUSALS:
        names[refused.reason].add(refused.__name__)

    assert set(names) == set(AssemblyReason)
    assert {reason: who for reason, who in names.items() if len(who) > 1} == SHARED


def test_every_error_of_the_module_is_a_refusal_a_404_or_a_422() -> None:
    """A new error class that a route would answer as something else fails here."""
    others = {leaf for leaf in _leaves(DomainError) if not issubclass(leaf, Refusal)}

    assert others == {
        error
        for error in (*NOT_FOUND, *INVALID)
        if error.__module__.startswith("mi_conjunto.assemblies.")
    }


def test_the_reasons_answered_403() -> None:
    assert {
        "may_not_read",
        "not_your_unit",
        "not_your_proxy",
        "not_a_resident",
        "unit_may_not_vote",
        "unit_not_present",
    } == FORBIDDEN
