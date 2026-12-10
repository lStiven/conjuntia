"""The minutes as a PDF, drawn with ReportLab (M11.6).

ReportLab is free (BSD), pure Python apart from Pillow, and its layout engine (platypus) gives
real tables that break across pages with a repeated header, which a long attendance list needs.
The output is deterministic (`invariant=1` fixes the document's dates and id), so the same data
always renders the same bytes. Fonts are the standard Helvetica family, which covers Spanish.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from io import BytesIO
from typing import Any, Final
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from mi_conjunto.assemblies.domain.assembly import local_text
from mi_conjunto.assemblies.domain.attendance import Method
from mi_conjunto.assemblies.domain.minutes import MinutesData, QuestionLine
from mi_conjunto.assemblies.domain.question import Ballot, Majority
from mi_conjunto.assemblies.domain.result import OptionTotal

INK: Final = colors.HexColor("#1f2937")
MUTED: Final = colors.HexColor("#6b7280")
ACCENT: Final = colors.HexColor("#0f4c5c")
BAND: Final = colors.HexColor("#f3f4f6")
LINE: Final = colors.HexColor("#d1d5db")
APPROVED: Final = colors.HexColor("#166534")
REJECTED: Final = colors.HexColor("#991b1b")

_OPTIONS: Final = {"yes": "Sí", "no": "No", "blank": "En blanco"}
_METHODS: Final = {Method.QR: "Código QR", Method.MANUAL: "Manual"}
_MAJORITIES: Final = {
    Majority.SIMPLE: "mayoría simple",
    Majority.QUALIFIED: "mayoría calificada (70 %)",
}
_BALLOTS: Final = {Ballot.OPEN: "votación abierta", Ballot.SECRET: "votación secreta"}


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()["BodyText"]
    body = ParagraphStyle("body", parent=base, fontName="Helvetica", fontSize=9.5, leading=13)
    return {
        "body": body,
        "muted": ParagraphStyle("muted", parent=body, textColor=MUTED, fontSize=8.5),
        "title": ParagraphStyle(
            "title",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=20,
            leading=24,
            textColor=ACCENT,
        ),
        "kicker": ParagraphStyle(
            "kicker", parent=body, fontName="Helvetica-Bold", fontSize=9, textColor=MUTED
        ),
        "h2": ParagraphStyle(
            "h2",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            textColor=ACCENT,
            spaceBefore=14,
            spaceAfter=6,
        ),
        "question": ParagraphStyle(
            "question", parent=body, fontName="Helvetica-Bold", fontSize=10.5, leading=14
        ),
        "cell": ParagraphStyle("cell", parent=body, fontSize=8.5, leading=11),
        "head": ParagraphStyle(
            "head",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            textColor=colors.white,
        ),
        "center": ParagraphStyle("center", parent=body, alignment=TA_CENTER),
    }


def _percent(part: Decimal, whole: Decimal) -> str:
    if whole == 0:
        return "0,00 %"
    return f"{part * 100 / whole:.2f} %".replace(".", ",")


def _coefficient(value: Decimal) -> str:
    return f"{value:.4f} %".replace(".", ",")


def _total(total: OptionTotal) -> list[str]:
    return [str(total.votes), _coefficient(total.coefficient)]


def _grid(rows: Sequence[list[Any]], widths: Sequence[float], *, header: bool) -> Table:
    table = Table(list(rows), colWidths=list(widths), repeatRows=1 if header else 0)
    commands: list[Any] = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        commands += [("BACKGROUND", (0, 0), (-1, 0), ACCENT)]
        commands += [("BACKGROUND", (0, n), (-1, n), BAND) for n in range(2, len(rows), 2)]
    table.setStyle(TableStyle(commands))
    return table


def _summary(data: MinutesData, styles: dict[str, ParagraphStyle]) -> Table:
    cell = styles["cell"]
    quorum = _percent(data.present_coefficient, data.coefficient_total)
    rows = [
        [Paragraph("<b>Fecha convocada</b>", cell), Paragraph(local_text(data.scheduled_at), cell)],
        [Paragraph("<b>Lugar</b>", cell), Paragraph(escape(data.location or "No indicado"), cell)],
        [Paragraph("<b>Apertura</b>", cell), Paragraph(local_text(data.opened_at), cell)],
        [Paragraph("<b>Cierre</b>", cell), Paragraph(local_text(data.closed_at), cell)],
        [
            Paragraph("<b>Unidades presentes</b>", cell),
            Paragraph(f"{len(data.attendance)} de {data.units_total}", cell),
        ],
        [
            Paragraph("<b>Coeficiente presente</b>", cell),
            Paragraph(
                f"{_coefficient(data.present_coefficient)} de "
                f"{_coefficient(data.coefficient_total)} ({quorum})",
                cell,
            ),
        ],
    ]
    return _grid(rows, (5 * cm, 12 * cm), header=False)


def _attendance(data: MinutesData, styles: dict[str, ParagraphStyle]) -> Table:
    head, cell = styles["head"], styles["cell"]
    rows: list[list[Paragraph]] = [
        [
            Paragraph(title, head)
            for title in ("Unidad", "Coeficiente", "Llegada", "Registro", "Representación")
        ]
    ]
    for line in data.attendance:
        rows.append(
            [
                Paragraph(escape(line.unit), cell),
                Paragraph(_coefficient(line.coefficient), cell),
                Paragraph(local_text(line.arrived_at), cell),
                Paragraph(_METHODS[line.method], cell),
                Paragraph("Por poder" if line.by_proxy else "Propietario", cell),
            ]
        )
    return _grid(rows, (3.2 * cm, 2.8 * cm, 5.2 * cm, 2.8 * cm, 3 * cm), header=True)


def _question(
    question: QuestionLine, styles: dict[str, ParagraphStyle], data: MinutesData
) -> list[Any]:
    cell, head = styles["cell"], styles["head"]
    result = question.result
    verdict_color = APPROVED if result.approved else REJECTED
    verdict = "APROBADA" if result.approved else "NO APROBADA"
    figures = [
        [Paragraph(title, head) for title in ("Opción", "Votos", "Coeficiente")],
        [Paragraph("Sí", cell), *[Paragraph(v, cell) for v in _total(result.yes)]],
        [Paragraph("No", cell), *[Paragraph(v, cell) for v in _total(result.no)]],
        [Paragraph("En blanco", cell), *[Paragraph(v, cell) for v in _total(result.blank)]],
    ]
    parts: list[Any] = [
        Paragraph(f"Pregunta {question.position}", styles["kicker"]),
        Paragraph(escape(question.text), styles["question"]),
        Paragraph(
            f"{_MAJORITIES[question.majority].capitalize()}, {_BALLOTS[question.ballot]}. "
            f"Abierta a las {local_text(question.opened_at)}; cerrada a las "
            f"{local_text(question.closed_at)}. Quórum al iniciar: "
            f"{_coefficient(question.quorum_coefficient)} "
            f"({_percent(question.quorum_coefficient, data.coefficient_total)}). "
            f"Unidades que votaron: {result.participated}.",
            styles["muted"],
        ),
        Spacer(1, 4),
        _grid(figures, (6 * cm, 3 * cm, 4 * cm), header=True),
        Spacer(1, 4),
        Paragraph(
            f'<font color="{verdict_color.hexval().replace("0x", "#")}"><b>{verdict}</b></font>',
            styles["body"],
        ),
    ]
    if not result.consistent:
        parts.append(
            Paragraph(
                "Atención: los votos contados no coincidieron con los registrados al cerrar.",
                styles["muted"],
            )
        )
    flowables: list[Any] = [KeepTogether(parts)]
    if question.unit_votes:
        rows = [[Paragraph("Unidad", head), Paragraph("Voto", head)]]
        rows += [
            [Paragraph(escape(unit), cell), Paragraph(_OPTIONS.get(option, option), cell)]
            for unit, option in question.unit_votes
        ]
        flowables += [Spacer(1, 6), _grid(rows, (6 * cm, 4 * cm), header=True)]
    return flowables


def _story(data: MinutesData, styles: dict[str, ParagraphStyle]) -> list[Any]:
    story: list[Any] = [
        Paragraph(escape(data.community.upper()), styles["kicker"]),
        Paragraph(f"Acta de asamblea: {escape(data.title)}", styles["title"]),
        Spacer(1, 10),
        _summary(data, styles),
        Paragraph("Asistencia", styles["h2"]),
        _attendance(data, styles),
        Paragraph("Preguntas y resultados", styles["h2"]),
    ]
    if data.questions:
        for question in data.questions:
            story += [*_question(question, styles, data), Spacer(1, 12)]
    else:
        story.append(Paragraph("No se sometió ninguna pregunta a votación.", styles["body"]))
    story += [
        Spacer(1, 16),
        Paragraph(
            f"Generada el {local_text(data.generated_at)} a partir de los registros de la "
            "asamblea. El coeficiente de cada unidad es el vigente al abrirla.",
            styles["muted"],
        ),
    ]
    return story


def _build(data: MinutesData, total_pages: int | None) -> tuple[bytes, int]:
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
        title=f"Acta de asamblea: {data.title}",
        author=data.community,
        invariant=1,
    )

    def footer(canvas: Canvas, _: Any) -> None:
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        of = "" if total_pages is None else f" de {total_pages}"
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Página {canvas.getPageNumber()}{of}")

    document.build(_story(data, _styles()), onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue(), int(document.page)


def render_minutes(data: MinutesData) -> bytes:
    """The PDF of the minutes. Drawn twice: the first pass counts the pages for "Página x de y"."""
    _, pages = _build(data, None)
    content, _ = _build(data, pages)
    return content
