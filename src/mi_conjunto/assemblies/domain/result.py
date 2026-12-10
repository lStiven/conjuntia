"""The result of a question (M11.5). Pure: no clock, no I/O.

Every figure is weighted by the coefficient copied when the assembly opened (rule 7), in
`Decimal`. The majority is a policy class chosen by the question, so the lawyer's answer on
sentence C-522 de 2002 and on the qualified majority replaces one class and not the flow.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Protocol

from mi_conjunto.assemblies.domain.question import Majority
from mi_conjunto.assemblies.domain.vote import VoteOption

QUALIFIED_SHARE: Final = Decimal(70)  # percent of the coefficients present at the start
HUNDRED: Final = Decimal(100)


@dataclass(frozen=True, slots=True)
class OptionTotal:
    votes: int
    coefficient: Decimal


ZERO: Final = OptionTotal(0, Decimal(0))


@dataclass(frozen=True, slots=True)
class Result:
    """What a question's votes add up to. `participated`: units that voted (an open ballot's
    votes, or a secret one's participations); `consistent`: the votes counted are the votes
    stored, which is checked every time the result is built."""

    yes: OptionTotal
    no: OptionTotal
    blank: OptionTotal
    participated: int
    quorum_coefficient: Decimal
    approved: bool
    consistent: bool

    def as_json(self) -> dict[str, object]:
        def total(option: OptionTotal) -> dict[str, object]:
            return {"votes": option.votes, "coefficient": format(option.coefficient, "f")}

        return {
            "yes": total(self.yes),
            "no": total(self.no),
            "blank": total(self.blank),
            "participated": self.participated,
            "quorum_coefficient": format(self.quorum_coefficient, "f"),
            "approved": self.approved,
            "consistent": self.consistent,
        }


def result_from_json(data: Mapping[str, object]) -> Result:
    """The official result as it was saved when the question closed."""

    def total(key: str) -> OptionTotal:
        raw = data[key]
        assert isinstance(raw, dict)
        return OptionTotal(int(raw["votes"]), Decimal(str(raw["coefficient"])))

    return Result(
        yes=total("yes"),
        no=total("no"),
        blank=total("blank"),
        participated=int(str(data["participated"])),
        quorum_coefficient=Decimal(str(data["quorum_coefficient"])),
        approved=bool(data["approved"]),
        consistent=bool(data["consistent"]),
    )


class MajorityPolicy(Protocol):
    def approved(self, tally: Mapping[VoteOption, OptionTotal], present: Decimal) -> bool: ...


class SimpleMajority:
    """More yes than no by coefficient; blank is not counted."""

    def approved(self, tally: Mapping[VoteOption, OptionTotal], present: Decimal) -> bool:
        return tally[VoteOption.YES].coefficient > tally[VoteOption.NO].coefficient


class QualifiedMajority:
    """Yes is at least 70 % of the coefficients of the units present at the start (approved
    design; pending the lawyer's reading of art. 46 and sentence C-522 de 2002)."""

    def approved(self, tally: Mapping[VoteOption, OptionTotal], present: Decimal) -> bool:
        return tally[VoteOption.YES].coefficient * HUNDRED >= QUALIFIED_SHARE * present


_POLICIES: Final[dict[Majority, MajorityPolicy]] = {
    Majority.SIMPLE: SimpleMajority(),
    Majority.QUALIFIED: QualifiedMajority(),
}


def build_result(
    majority: Majority,
    counted: Mapping[VoteOption, OptionTotal],
    *,
    participated: int,
    stored: int,
    quorum_coefficient: Decimal,
) -> Result:
    """The result of the votes counted. `stored`: how many votes (or participations) the
    database holds for the question, to be compared with what was counted."""
    tally = {option: counted.get(option, ZERO) for option in VoteOption}
    return Result(
        yes=tally[VoteOption.YES],
        no=tally[VoteOption.NO],
        blank=tally[VoteOption.BLANK],
        participated=participated,
        quorum_coefficient=quorum_coefficient,
        approved=_POLICIES[majority].approved(tally, quorum_coefficient),
        consistent=sum(total.votes for total in tally.values()) == stored == participated,
    )
