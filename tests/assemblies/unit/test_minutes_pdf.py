"""The minutes as a PDF (M11.6): a valid document, deterministic, paginated."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from mi_conjunto.assemblies.adapters.minutes_pdf import render_minutes
from mi_conjunto.assemblies.domain.attendance import Method
from mi_conjunto.assemblies.domain.minutes import AttendanceLine, MinutesData, QuestionLine
from mi_conjunto.assemblies.domain.question import Ballot, Majority
from mi_conjunto.assemblies.domain.result import OptionTotal, Result

OPENED = datetime(2026, 3, 1, 15, 0, tzinfo=UTC)


def _result(*, approved: bool = True, consistent: bool = True) -> Result:
    return Result(
        yes=OptionTotal(2, Decimal("50")),
        no=OptionTotal(1, Decimal("25")),
        blank=OptionTotal(0, Decimal(0)),
        participated=3,
        quorum_coefficient=Decimal("75"),
        approved=approved,
        consistent=consistent,
    )


def _question(
    position: int, ballot: Ballot, *, text: str = "¿Aprueba el presupuesto?"
) -> QuestionLine:
    return QuestionLine(
        position=position,
        text=text,
        majority=Majority.QUALIFIED,
        ballot=ballot,
        opened_at=OPENED,
        closed_at=OPENED + timedelta(minutes=10),
        quorum_coefficient=Decimal("75"),
        result=_result(approved=position % 2 == 1, consistent=position != 3),
        unit_votes=(("Torre 1 101", "yes"), ("Torre 1 102", "no")) if ballot is Ballot.OPEN else (),
    )


def _data(
    *, units: int = 4, questions: int = 2, title: str = "Ordinaria <2026> & más"
) -> MinutesData:
    return MinutesData(
        community="Conjunto Ñandú",
        title=title,
        location=None,
        scheduled_at=OPENED,
        opened_at=OPENED,
        closed_at=OPENED + timedelta(hours=2),
        units_total=units,
        coefficient_total=Decimal(100),
        attendance=tuple(
            AttendanceLine(
                unit=f"Torre 1 {100 + n}",
                coefficient=Decimal("0.5"),
                arrived_at=OPENED + timedelta(minutes=n),
                method=Method.MANUAL if n % 2 else Method.QR,
                by_proxy=n % 3 == 0,
            )
            for n in range(units)
        ),
        questions=tuple(
            _question(n + 1, Ballot.OPEN if n % 2 == 0 else Ballot.SECRET) for n in range(questions)
        ),
        generated_at=OPENED + timedelta(hours=3),
    )


def _pages(pdf: bytes) -> int:
    return len(re.findall(rb"/Type /Page\b(?!s)", pdf))


def test_the_minutes_are_a_pdf_and_the_same_data_renders_the_same_bytes() -> None:
    first = render_minutes(_data())
    assert first.startswith(b"%PDF-") and first.rstrip().endswith(b"%%EOF")
    assert render_minutes(_data()) == first
    assert render_minutes(_data(questions=1)) != first


def test_a_long_attendance_list_runs_over_several_pages() -> None:
    assert _pages(render_minutes(_data(units=4, questions=1))) == 1
    assert _pages(render_minutes(_data(units=400, questions=3))) > 3


def test_markup_in_a_title_is_text_and_an_assembly_without_questions_renders() -> None:
    pdf = render_minutes(_data(questions=0, title="<b>Extra</b> & <unclosed"))
    assert pdf.startswith(b"%PDF-")
