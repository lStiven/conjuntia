"""Why the module refuses something: a closed list of reason codes. Pure: no clock, no I/O.

The web app turns the code into its own Spanish text. The exception's message is English, for
whoever reads the API, and is never shown on a screen.
"""

from __future__ import annotations

from enum import StrEnum
from typing import ClassVar

from mi_conjunto.shared.api import DomainError


class AssemblyReason(StrEnum):
    # Who asks, or the unit they ask for, may not.
    MAY_NOT_READ = "may_not_read"
    NOT_YOUR_UNIT = "not_your_unit"
    NOT_YOUR_PROXY = "not_your_proxy"
    NOT_A_RESIDENT = "not_a_resident"
    UNIT_MAY_NOT_VOTE = "unit_may_not_vote"
    UNIT_NOT_PRESENT = "unit_not_present"
    # Convening.
    NO_RECIPIENTS = "no_recipients"
    IDEMPOTENCY_KEY_REUSED = "idempotency_key_reused"
    # Opening.
    NOT_CONVENED = "not_convened"
    DEADLINE_NOT_REACHED = "deadline_not_reached"
    NOT_THE_DAY = "not_the_day"
    UNITS_MISMATCH = "units_mismatch"
    COEFFICIENTS_OUT_OF_TOLERANCE = "coefficients_out_of_tolerance"
    # The state of the assembly.
    ASSEMBLY_NOT_OPEN = "assembly_not_open"
    ASSEMBLY_NOT_CONVENED = "assembly_not_convened"
    ASSEMBLY_FINISHED = "assembly_finished"
    ASSEMBLY_NOT_CLOSED = "assembly_not_closed"
    QUESTION_STILL_OPEN = "question_still_open"
    # Attendance.
    ENTRY_CLOSED = "entry_closed"
    UNIT_WITHOUT_OWNER = "unit_without_owner"
    # Proxies. `HOLDER_NOT_FOUND` is the only one answered 404, whatever hides the holder.
    HOLDER_NOT_FOUND = "holder_not_found"
    PROXIES_CLOSED = "proxies_closed"
    UNIT_ALREADY_REPRESENTED = "unit_already_represented"
    PROXY_LIMIT_REACHED = "proxy_limit_reached"
    PROXY_NOT_GRANTED = "proxy_not_granted"
    PERSON_BUSY = "person_busy"
    UNIT_BUSY = "unit_busy"
    # Questions.
    QUESTION_NOT_DRAFT = "question_not_draft"
    QUESTION_NOT_OPEN = "question_not_open"
    QUESTION_NOT_STARTED = "question_not_started"
    ANOTHER_QUESTION_OPEN = "another_question_open"
    NO_QUORUM = "no_quorum"
    # Votes. `ALREADY_VOTED` is a repeat on a secret ballot: it never hints at the option.
    DIFFERENT_VOTE = "different_vote"
    ALREADY_VOTED = "already_voted"


class Refusal(DomainError):
    """A rule stops what was asked. Every class that is raised sets its `reason`."""

    reason: ClassVar[AssemblyReason]
