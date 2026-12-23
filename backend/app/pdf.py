"""Arma el PDF de un archivo generado, con los mismos datos de su vista previa."""

import unicodedata
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    CondPageBreak,
    Flowable,
    LongTable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

from app.files import HEADER_COLOR, ExcelPreview, SheetPreview, WordPreview

# Vienen con ReportLab y tienen los acentos y símbolos del español.
FONT, BOLD = "Vera", "VeraBd"
for name in (FONT, BOLD):
    pdfmetrics.registerFont(TTFont(name, f"{name}.ttf"))
_GLYPHS = pdfmetrics.getFont(FONT).face.charToGlyph

INK = colors.HexColor("#0f2a1f")
LINE = colors.HexColor("#c4d6cb")
MARGIN = 45
MAX_PORTRAIT_COLUMNS = 5
# Lo que tiene que quedar libre para no dejar un subtítulo solo al pie de la página.
ROOM_AFTER_HEADING = 90

_BASE = ParagraphStyle("base", fontName=FONT, fontSize=9.5, leading=14, textColor=INK)
_TITLE = ParagraphStyle(
    "title", _BASE, fontName=BOLD, fontSize=18, leading=23, spaceAfter=12
)
_HEADING = ParagraphStyle(
    "heading", _BASE, fontName=BOLD, fontSize=12.5, leading=17, spaceBefore=12, spaceAfter=5
)
_TEXT = ParagraphStyle("text", _BASE, spaceAfter=7)
_BULLET = ParagraphStyle("bullet", _TEXT, leftIndent=14, bulletIndent=3, spaceAfter=4)
_CAPTION = ParagraphStyle("caption", _BASE, fontName=BOLD, spaceBefore=4, spaceAfter=5)


def render_pdf(title: str, preview: ExcelPreview | WordPreview) -> bytes:
    if isinstance(preview, WordPreview):
        size, story = A4, _word_story
    else:
        columns = max((len(sheet.headers) for sheet in preview.sheets), default=0)
        size = landscape(A4) if columns > MAX_PORTRAIT_COLUMNS else A4
        story = _excel_story
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=size,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN + 10,
        title=title,
        author="RAG Empresas",
        lang="es-AR",
    )
    # El marco de la página tiene 6 puntos de aire de cada lado.
    parts = [Paragraph(_markup(title), _TITLE), *story(preview, document.width - 12)]
    document.build(parts, onFirstPage=_number_page, onLaterPages=_number_page)
    return output.getvalue()


def _word_story(preview: WordPreview, width: float) -> list[Flowable]:
    story: list[Flowable] = []
    for block in preview.blocks:
        references = ""
        if block.references:
            numbers = ", ".join(map(str, block.references))
            references = f' <font size="7">[{numbers}]</font>'
        text = _markup(block.text)
        if block.type == "heading":
            story += _heading(text)
        elif block.type == "bullet":
            story.append(Paragraph(text + references, _BULLET, bulletText="•"))
        elif block.type == "paragraph":
            story.append(Paragraph(text + references, _TEXT))
        else:
            if text or references:
                story += _heading(text + references, _CAPTION)
            if block.table:
                story += [_table(block.table, width), Spacer(1, 10)]
    if preview.sources:
        story += _heading("Fuentes")
        story += [
            Paragraph(f"[{number}] {_markup(label)}", _TEXT)
            for number, label in enumerate(preview.sources, start=1)
        ]
    return story


def _excel_story(preview: ExcelPreview, width: float) -> list[Flowable]:
    story: list[Flowable] = []
    for sheet in preview.sheets:
        if len(preview.sheets) > 1:
            story += _heading(_markup(sheet.name))
        story += [_sheet_table(sheet, width), Spacer(1, 14)]
    return story


def _heading(text: str, style: ParagraphStyle = _HEADING) -> list[Flowable]:
    return [CondPageBreak(ROOM_AFTER_HEADING), Paragraph(text, style)]


def _sheet_table(sheet: SheetPreview, width: float) -> LongTable:
    rows = [sheet.headers, *sheet.rows]
    if sheet.total:
        rows.append(sheet.total)
    return _table(rows, width, sheet.numeric, has_total=sheet.total is not None)


def _table(
    rows: list[list[str]],
    width: float,
    numeric: list[bool] | None = None,
    has_total: bool = False,
) -> LongTable:
    columns = max(map(len, rows))
    numeric = numeric or [False] * columns
    size = 8.5 if columns <= 6 else 7.5 if columns <= 9 else 6
    normal = ParagraphStyle("cell", _BASE, fontSize=size, leading=size * 1.35)
    bold = ParagraphStyle("bold", normal, fontName=BOLD)

    def style(line: int, column: int) -> ParagraphStyle:
        strong = line == 0 or (has_total and line == len(rows) - 1)
        base = bold if strong else normal
        return ParagraphStyle("number", base, alignment=TA_RIGHT) if numeric[column] else base

    styles = {
        (strong, column): style(0 if strong else 1, column)
        for strong in (True, False)
        for column in range(columns)
    }
    cells = []
    for line, row in enumerate(rows):
        strong = line == 0 or (has_total and line == len(rows) - 1)
        texts = row + [""] * (columns - len(row))
        cells.append(
            [Paragraph(_markup(text), styles[strong, i]) for i, text in enumerate(texts)]
        )
    table = LongTable(
        cells,
        colWidths=_column_widths(rows, columns, width, size),
        repeatRows=1,
        splitInRow=1,  # Una celda más alta que la hoja sigue en la siguiente.
    )
    table.setStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(f"#{HEADER_COLOR}")),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
    )
    return table


def _column_widths(
    rows: list[list[str]], columns: int, width: float, size: float
) -> list[float]:
    """Reparte el ancho según lo que ocupa cada columna, sin cortar palabras si se puede."""

    def measure(text: str) -> float:
        return pdfmetrics.stringWidth(text, BOLD, size)

    wanted, needed = [], []
    for column in range(columns):
        texts = [row[column] for row in rows if column < len(row)]
        longest = max((line for text in texts for line in text.split("\n")), key=len, default="")
        word = max((word for text in texts for word in text.split()), key=len, default="")
        needed.append(min(measure(word), width / 3) + 10)
        wanted.append(max(min(measure(longest), width / 2) + 10, needed[-1]))
    # Entra todo, o ni siquiera lo mínimo: se estira o se achica en proporción.
    for widths in (wanted, needed):
        if (sum(widths) <= width) == (widths is wanted):
            return [width * share / sum(widths) for share in widths]
    # Todas tienen lo mínimo; lo que sobra va a las que quieren más.
    spare = (width - sum(needed)) / (sum(wanted) - sum(needed))
    return [low + (high - low) * spare for low, high in zip(needed, wanted, strict=True)]


def _markup(text: str) -> str:
    """ReportLab lee una especie de HTML: lo que venga de un documento tiene que ir escapado."""
    return escape("".join(map(_printable, text))).replace("\n", "<br/>")


def _printable(character: str) -> str:
    if character == "\n" or ord(character) in _GLYPHS:
        return character
    # Una letra o un símbolo que la fuente no tiene: el más parecido que sí tenga.
    simple = unicodedata.normalize("NFKD", character)
    return "".join(c for c in simple if ord(c) in _GLYPHS) or "?"


def _number_page(canvas, document) -> None:
    canvas.saveState()
    canvas.setFont(FONT, 7.5)
    canvas.setFillColor(INK)
    canvas.drawRightString(document.pagesize[0] - MARGIN, MARGIN - 12, f"Página {document.page}")
    canvas.restoreState()
