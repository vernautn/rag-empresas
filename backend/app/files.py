"""Genera archivos Word y Excel a partir del contenido que arma la IA."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Literal

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel

from app.brand import Brand, color_over
from app.text import Text
from app.word_brand import dress

_NUMBER = re.compile(r"-?(0|[1-9]\d{0,14})(\.\d+)?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

HEADER_COLOR = "DCEFE4"
MONEY_FORMAT = "#,##0.00"
MAX_COLUMN_WIDTH = 60

type FileFormat = Literal["docx", "xlsx", "pdf"]

# En qué formatos se puede descargar cada archivo. El primero es el que se pidió.
DOWNLOADS: dict[str, tuple[FileFormat, ...]] = {
    "docx": ("docx", "pdf"),
    "xlsx": ("xlsx", "pdf"),
    "pdf": ("pdf", "docx"),
}
MEDIA_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}

type Value = str | int | float | date


# Los campos no llevan valores por defecto: Gemini no los acepta en el esquema.
class Column(BaseModel):
    name: Text
    type: Literal["text", "number", "money", "date"]
    total: bool


class Row(BaseModel):
    cells: list[Text]
    sources: list[int]


class Sheet(BaseModel):
    name: Text
    columns: list[Column]
    rows: list[Row]


class ExcelContent(BaseModel):
    title: Text
    summary: Text
    sheets: list[Sheet]


class Block(BaseModel):
    type: Literal["heading", "paragraph", "bullet", "table"]
    text: Text
    table: list[list[Text]]
    sources: list[int]


class WordContent(BaseModel):
    title: Text
    summary: Text
    blocks: list[Block]


class SheetPreview(BaseModel):
    name: str
    headers: list[str]
    numeric: list[bool]
    rows: list[list[str]]
    total: list[str] | None


class ExcelPreview(BaseModel):
    format: Literal["xlsx"]
    sheets: list[SheetPreview]


class BlockPreview(BaseModel):
    type: Literal["heading", "paragraph", "bullet", "table"]
    text: str
    table: list[list[str]]
    references: list[int]


class WordPreview(BaseModel):
    format: Literal["docx"]
    title: str
    blocks: list[BlockPreview]
    sources: list[str]


class GeneratedFile(BaseModel):
    """Lo que se guarda. `labels` dice a qué documento corresponde cada número citado."""

    content: ExcelContent | WordContent
    labels: dict[int, str]
    as_pdf: bool = False  # Se pidió un PDF: por dentro es un documento de texto.

    @property
    def extension(self) -> FileFormat:
        if self.as_pdf:
            return "pdf"
        return "xlsx" if isinstance(self.content, ExcelContent) else "docx"

    @property
    def filename(self) -> str:
        title = re.sub(r'[\\/:*?"<>|\s_]+', " ", self.content.title)[:80].strip(" .")
        return f"{title or 'Archivo'}.{self.extension}"

    def render(self, brand: Brand | None = None) -> bytes:
        """El Word o el Excel, que no lleva la imagen de la empresa. El PDF lo arma `app.pdf`."""
        if isinstance(self.content, ExcelContent):
            return _render_excel(self.content, self.labels)
        return _render_word(self.content, self.labels, brand)

    def preview(self) -> ExcelPreview | WordPreview:
        if isinstance(self.content, ExcelContent):
            return _preview_excel(self.content, self.labels)
        return _preview_word(self.content, self.labels)


def cited_numbers(content: ExcelContent | WordContent) -> list[int]:
    """Fragmentos citados, sin repetir. Vacío si no hay nada para poner en el archivo."""
    if isinstance(content, ExcelContent):
        parts = [row for sheet in content.sheets for row in sheet.rows if any(row.cells)]
    else:
        parts = [block for block in content.blocks if block.text or block.table]
    return list(dict.fromkeys(number for part in parts for number in part.sources))


@dataclass(frozen=True)
class _Table:
    """Una hoja lista para escribir. La usan el Excel y la vista previa, para que coincidan."""

    name: str
    headers: list[str]
    kinds: list[str]
    rows: list[list[Value]]
    totals: list[int]  # Posición de las columnas que se suman.


def _tables(content: ExcelContent, labels: dict[int, str]) -> list[_Table]:
    tables = []
    for sheet in content.sheets:
        if not sheet.rows:
            continue
        width = max(len(sheet.columns), *(len(row.cells) for row in sheet.rows))
        extra = width - len(sheet.columns)
        headers = [column.name for column in sheet.columns] + [""] * extra + ["Fuente"]
        kinds = [column.type for column in sheet.columns] + ["text"] * (extra + 1)
        rows = []
        for row in sheet.rows:
            sources = "\n".join(dict.fromkeys(labels[n] for n in row.sources if n in labels))
            texts = row.cells + [""] * (width - len(row.cells)) + [sources]
            rows.append([_value(text, kind) for text, kind in zip(texts, kinds, strict=True)])
        totals = [
            index
            for index, column in enumerate(sheet.columns)
            if column.total and _can_add([row[index] for row in rows])
        ]
        name = re.sub(r"[\\/*?:\[\]]+", " ", sheet.name)[:28].strip(" '")
        tables.append(_Table(name or "Hoja", headers, kinds, rows, totals))
    return tables


def _value(text: str, kind: str) -> Value:
    """Número o fecha, si la celda lo es de verdad. Si no, el texto como vino."""
    if kind in ("number", "money") and _NUMBER.fullmatch(text):
        return float(text) if "." in text else int(text)
    if kind == "date" and _DATE.fullmatch(text):
        try:
            day = date.fromisoformat(text)
        except ValueError:
            return text
        return day if day.year >= 1900 else text  # Excel no maneja fechas anteriores.
    return text


def _can_add(values: list[Value]) -> bool:
    """Un total que saltea lo que no es número estaría mal: en ese caso no se pone."""
    filled = [value for value in values if value != ""]
    return bool(filled) and all(isinstance(value, int | float) for value in filled)


def _render_excel(content: ExcelContent, labels: dict[int, str]) -> bytes:
    book = Workbook()
    book.remove(book.active)
    book.properties.creator = "RAG Empresas"
    for table in _tables(content, labels):
        worksheet = book.create_sheet(table.name)
        for index, header in enumerate(table.headers, start=1):
            cell = worksheet.cell(1, index)
            _write(cell, header, "text")
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor=HEADER_COLOR)
        for line, row in enumerate(table.rows, start=2):
            for index, value in enumerate(row, start=1):
                _write(worksheet.cell(line, index), value, table.kinds[index - 1])

        last = len(table.rows) + 1
        for index, kind in enumerate(table.kinds):
            letter = get_column_letter(index + 1)
            shown = [table.headers[index], *(_show(row[index], kind) for row in table.rows)]
            longest = max(len(line) for text in shown for line in text.split("\n"))
            worksheet.column_dimensions[letter].width = min(longest + 3, MAX_COLUMN_WIDTH)
            if index in table.totals:
                total = worksheet.cell(last + 1, index + 1, f"=SUM({letter}2:{letter}{last})")
                total.number_format = MONEY_FORMAT if kind == "money" else "General"
                total.font = Font(bold=True)
        if table.totals and 0 not in table.totals:
            worksheet.cell(last + 1, 1, "Total").font = Font(bold=True)
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = f"A1:{get_column_letter(len(table.headers))}{last}"
    return _saved(book)


def _write(cell: Cell, value: Value, kind: str) -> None:
    cell.alignment = Alignment(vertical="top", wrap_text=True)
    if value == "":
        return
    cell.value = value
    if isinstance(value, date):
        cell.number_format = "DD/MM/YYYY"
    elif isinstance(value, str):
        # Un documento podría traer una fórmula: siempre se escribe como texto.
        cell.data_type = "s"
        if value.startswith("="):
            cell.quotePrefix = True  # Para que siga siendo texto si alguien edita la celda.
    elif kind == "money":
        cell.number_format = MONEY_FORMAT


def _show(value: Value, kind: str) -> str:
    """Como se ve la celda en un Excel en español."""
    if isinstance(value, date):
        return f"{value:%d/%m/%Y}"
    if isinstance(value, str):
        return value
    if kind == "money":
        return f"{value:,.2f}".translate(str.maketrans(",.", ".,"))
    return format(Decimal(repr(value)), "f").replace(".", ",")


def _preview_excel(content: ExcelContent, labels: dict[int, str]) -> ExcelPreview:
    sheets = []
    for table in _tables(content, labels):
        total = None
        if table.totals:
            total = [""] * len(table.headers)
            total[0] = "Total"
            for index in table.totals:
                added = sum(Decimal(repr(row[index])) for row in table.rows if row[index] != "")
                total[index] = _show(
                    float(added) if added % 1 else int(added), table.kinds[index]
                )
        sheets.append(
            SheetPreview(
                name=table.name,
                headers=table.headers,
                numeric=[kind in ("number", "money") for kind in table.kinds],
                rows=[
                    [_show(value, kind) for value, kind in zip(row, table.kinds, strict=True)]
                    for row in table.rows
                ],
                total=total,
            )
        )
    return ExcelPreview(format="xlsx", sheets=sheets)


def _preview_word(content: WordContent, labels: dict[int, str]) -> WordPreview:
    """Los bloques que van en el Word, con las fuentes numeradas en orden de aparición."""
    numbers: dict[str, int] = {}
    blocks = []
    for block in content.blocks:
        table = [row for row in block.table if row] if block.type == "table" else []
        if not block.text and not table:
            continue
        cited = [labels[n] for n in block.sources if n in labels and block.type != "heading"]
        references = [numbers.setdefault(label, len(numbers) + 1) for label in cited]
        blocks.append(
            BlockPreview(
                type=block.type,
                text=block.text,
                table=table,
                references=list(dict.fromkeys(references)),
            )
        )
    return WordPreview(format="docx", title=content.title, blocks=blocks, sources=list(numbers))


def _render_word(content: WordContent, labels: dict[int, str], brand: Brand | None) -> bytes:
    preview = _preview_word(content, labels)
    document = Document()
    document.core_properties.author = "RAG Empresas"
    document.core_properties.title = content.title[:255]
    for language in document.styles.element.iter(qn("w:lang")):
        language.set(qn("w:val"), "es-AR")  # Si no, Word marca todo como error de ortografía.

    if brand:
        dress(document, brand)
    color = brand.data.color if brand else ""

    document.add_heading(preview.title, level=0)
    for block in preview.blocks:
        if block.type == "heading":
            document.add_heading(block.text, level=1)
            continue
        if block.type == "table":
            if block.text:
                document.add_paragraph().add_run(block.text).bold = True
            if block.table:
                _add_table(document, block.table, color)
            paragraph = document.add_paragraph()
        else:
            style = "List Bullet" if block.type == "bullet" else None
            paragraph = document.add_paragraph(block.text, style=style)
        if block.references:
            run = paragraph.add_run(f" [{', '.join(map(str, block.references))}]")
            run.font.size = Pt(8)
            run.font.color.rgb = RGBColor(0x44, 0x58, 0x4D)
    if preview.sources:
        document.add_heading("Fuentes", level=1)
        for number, label in enumerate(preview.sources, start=1):
            document.add_paragraph(f"[{number}] {label}")
    return _saved(document)


def _add_table(document, rows: list[list[str]], color: str) -> None:
    width = max(map(len, rows))
    table = document.add_table(rows=len(rows), cols=width, style="Table Grid")
    for index, (row, texts) in enumerate(zip(table.rows, rows, strict=True)):
        for cell, text in zip(row.cells, texts):
            run = cell.paragraphs[0].add_run(text)
            if index == 0:
                run.bold = True
                if color:
                    run.font.color.rgb = RGBColor.from_string(color_over(color)[1:].upper())
                shading = OxmlElement("w:shd")
                shading.set(qn("w:val"), "clear")
                shading.set(qn("w:fill"), color[1:].upper() or HEADER_COLOR)
                cell._tc.get_or_add_tcPr().append(shading)
    # Si la tabla sigue en otra página, el encabezado se repite.
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))


def _saved(file) -> bytes:
    output = BytesIO()
    file.save(output)
    return output.getvalue()
