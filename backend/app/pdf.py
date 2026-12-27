"""Arma el PDF de un archivo generado, con los mismos datos de su vista previa."""

import unicodedata
from dataclasses import dataclass
from functools import cache, partial
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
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

from app.brand import INK, Brand, BrandData, color_over, text_color
from app.files import (
    HEADER_COLOR,
    ExcelPreview,
    FileFormat,
    GeneratedFile,
    SheetPreview,
    WordPreview,
)

# Vienen con ReportLab y tienen los acentos y símbolos del español.
for name in ("Vera", "VeraBd"):
    pdfmetrics.registerFont(TTFont(name, f"{name}.ttf"))
# La común y la negrita. Vera es muy parecida a Verdana, y Helvetica a Arial.
FONTS = {
    "": ("Vera", "VeraBd"),
    "verdana": ("Vera", "VeraBd"),
    "arial": ("Helvetica", "Helvetica-Bold"),
    "times": ("Times-Roman", "Times-Bold"),
}

LINE = colors.HexColor("#c4d6cb")
MARGIN = 45
MAX_PORTRAIT_COLUMNS = 5
# Lo que tiene que quedar libre para no dejar un subtítulo solo al pie de la página.
ROOM_AFTER_HEADING = 90
MAX_LOGO = 142, 45  # Lo mismo que en el Word.
PADDING = 6  # El aire que deja ReportLab a cada lado del texto.


class _Look:
    """La letra y los colores."""

    def __init__(self, data: BrandData) -> None:
        self.font, self.bold = FONTS[data.font]
        self.fill = data.color or f"#{HEADER_COLOR}"
        self.on_fill = color_over(data.color) if data.color else INK
        accent = {"fontName": self.bold}
        if data.color:
            accent["textColor"] = text_color(data.color)
        base = ParagraphStyle("base", fontName=self.font, fontSize=9.5, leading=14, textColor=INK)
        self.base = base
        self.title = ParagraphStyle(
            "title", base, fontSize=18, leading=23, spaceAfter=12, **accent
        )
        self.heading = ParagraphStyle(
            "heading", base, fontSize=12.5, leading=17, spaceBefore=12, spaceAfter=5, **accent
        )
        self.text = ParagraphStyle("text", base, spaceAfter=7)
        self.bullet = ParagraphStyle(
            "bullet", self.text, leftIndent=14, bulletIndent=3, spaceAfter=4
        )
        self.caption = ParagraphStyle(
            "caption", base, fontName=self.bold, spaceBefore=4, spaceAfter=5
        )
        self.small = ParagraphStyle("small", base, fontSize=7.5, leading=10)

    def markup(self, text: str) -> str:
        """ReportLab lee una especie de HTML: lo que venga de un documento va escapado."""
        shown = "".join(_printable(character, self.font) for character in text)
        return escape(shown).replace("\n", "<br/>")


def render_file(file: GeneratedFile, format: FileFormat, brand: Brand | None = None) -> bytes:
    if format == "pdf":
        return render_pdf(file.content.title, file.preview(), brand)
    return file.render(brand)


def render_pdf(
    title: str, preview: ExcelPreview | WordPreview, brand: Brand | None = None
) -> bytes:
    look = _Look(brand.data if brand else BrandData())
    if isinstance(preview, WordPreview):
        size, story = A4, _word_story
    else:
        columns = max((len(sheet.headers) for sheet in preview.sheets), default=0)
        size = landscape(A4) if columns > MAX_PORTRAIT_COLUMNS else A4
        story = _excel_story
    header = _header(brand, look, size[0] - 2 * (MARGIN + PADDING)) if brand else None
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=size,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN + (header.height + 14 if header else 0),
        bottomMargin=MARGIN + 10,
        title=title,
        author="RAG Empresas",
        lang="es-AR",
    )
    parts = [Paragraph(look.markup(title), look.title), *story(preview, look, document.width - 2 * PADDING)]
    decorate = partial(_decorate, look, brand, header)
    document.build(parts, onFirstPage=decorate, onLaterPages=decorate)
    return output.getvalue()


def _word_story(preview: WordPreview, look: _Look, width: float) -> list[Flowable]:
    story: list[Flowable] = []
    for block in preview.blocks:
        references = ""
        if block.references:
            numbers = ", ".join(map(str, block.references))
            references = f' <font size="7">[{numbers}]</font>'
        text = look.markup(block.text)
        if block.type == "heading":
            story += _heading(text, look.heading)
        elif block.type == "bullet":
            story.append(Paragraph(text + references, look.bullet, bulletText="•"))
        elif block.type == "paragraph":
            story.append(Paragraph(text + references, look.text))
        else:
            if text or references:
                story += _heading(text + references, look.caption)
            if block.table:
                story += [_table(block.table, look, width), Spacer(1, 10)]
    if preview.sources:
        story += _heading("Fuentes", look.heading)
        story += [
            Paragraph(f"[{number}] {look.markup(label)}", look.text)
            for number, label in enumerate(preview.sources, start=1)
        ]
    return story


def _excel_story(preview: ExcelPreview, look: _Look, width: float) -> list[Flowable]:
    story: list[Flowable] = []
    for sheet in preview.sheets:
        if len(preview.sheets) > 1:
            story += _heading(look.markup(sheet.name), look.heading)
        story += [_sheet_table(sheet, look, width), Spacer(1, 14)]
    return story


def _heading(text: str, style: ParagraphStyle) -> list[Flowable]:
    return [CondPageBreak(ROOM_AFTER_HEADING), Paragraph(text, style)]


def _sheet_table(sheet: SheetPreview, look: _Look, width: float) -> LongTable:
    rows = [sheet.headers, *sheet.rows]
    if sheet.total:
        rows.append(sheet.total)
    return _table(rows, look, width, sheet.numeric, has_total=sheet.total is not None)


def _table(
    rows: list[list[str]],
    look: _Look,
    width: float,
    numeric: list[bool] | None = None,
    has_total: bool = False,
) -> LongTable:
    columns = max(map(len, rows))
    numeric = numeric or [False] * columns
    size = 8.5 if columns <= 6 else 7.5 if columns <= 9 else 6
    normal = ParagraphStyle("cell", look.base, fontSize=size, leading=size * 1.35)
    bold = ParagraphStyle("bold", normal, fontName=look.bold)
    head = ParagraphStyle("head", bold, textColor=look.on_fill)
    # Uno por columna, para no crear uno por celda.
    normals, bolds, heads = (
        [
            ParagraphStyle("number", style, alignment=TA_RIGHT) if is_number else style
            for is_number in numeric
        ]
        for style in (normal, bold, head)
    )
    cells = []
    for line, row in enumerate(rows):
        last = has_total and line == len(rows) - 1
        styles = heads if line == 0 else bolds if last else normals
        texts = row + [""] * (columns - len(row))
        cells.append(
            [Paragraph(look.markup(text), style) for text, style in zip(texts, styles, strict=True)]
        )
    table = LongTable(
        cells,
        colWidths=_column_widths(rows, columns, width, look.bold, size),
        repeatRows=1,
        splitInRow=1,  # Una celda más alta que la hoja sigue en la siguiente.
    )
    table.setStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(look.fill)),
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
    rows: list[list[str]], columns: int, width: float, font: str, size: float
) -> list[float]:
    """Reparte el ancho según lo que ocupa cada columna, sin cortar palabras si se puede."""

    def measure(text: str) -> float:
        return pdfmetrics.stringWidth(text, font, size)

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


@cache
def _printable(character: str, font: str) -> str:
    if character == "\n" or _has(font, character):
        return character
    # Una letra o un símbolo que la fuente no tiene: el más parecido que sí tenga.
    simple = unicodedata.normalize("NFKD", character)
    return "".join(c for c in simple if _has(font, c)) or "?"


def _has(font: str, character: str) -> bool:
    if font == "Vera":
        return ord(character) in pdfmetrics.getFont(font).face.charToGlyph
    try:
        return bool(character.encode("cp1252"))  # Las que ya trae cualquier lector de PDF.
    except UnicodeEncodeError:
        return False


@dataclass(frozen=True)
class _Header:
    brand: Brand
    lines: list[Paragraph]
    logo_size: tuple[float, float]
    text_width: float
    height: float

    def draw(self, canvas, left: float, right: float, top: float) -> None:
        if self.brand.logo:
            width, height = self.logo_size
            logo = ImageReader(BytesIO(self.brand.logo))
            canvas.drawImage(logo, left, top - height, width, height, mask="auto")
        for line in self.lines:
            top -= line.height
            line.drawOn(canvas, right - self.text_width, top)


def _header(brand: Brand, look: _Look, width: float) -> _Header | None:
    if not brand.has_header:
        return None
    logo_size, style = (0, 0), look.small
    if brand.logo:
        logo_size = brand.logo_size(*MAX_LOGO)
        width *= 0.6  # Lo demás es para el logo, que va a la izquierda.
        style = ParagraphStyle("right", style, alignment=TA_RIGHT)
    name = ParagraphStyle("name", style, fontName=look.bold, fontSize=10, leading=13)
    lines = [Paragraph(look.markup(line), style) for line in brand.details]
    if brand.data.legal_name:
        lines.insert(0, Paragraph(look.markup(brand.data.legal_name), name))
    text_height = sum(line.wrap(width, A4[1])[1] for line in lines)
    return _Header(brand, lines, logo_size, width, max(logo_size[1], text_height))


def _decorate(look: _Look, brand: Brand | None, header: _Header | None, canvas, document) -> None:
    """Lo que va en todas las páginas."""
    width, height = document.pagesize
    left = MARGIN + PADDING if brand else MARGIN
    right = width - left
    canvas.saveState()
    if header:
        header.draw(canvas, left, right, height - MARGIN + 10)
    canvas.setFont(look.font, 7.5)
    canvas.setFillColor(INK)
    canvas.drawRightString(right, MARGIN - 12, f"Página {document.page}")
    if brand and brand.data.footer:
        text = Paragraph(look.markup(brand.data.footer), look.small)
        _, text_height = text.wrap(right - left - 70, MARGIN)
        text.drawOn(canvas, left, MARGIN - 4 - text_height)
    canvas.restoreState()
