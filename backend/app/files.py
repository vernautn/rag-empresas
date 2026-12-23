"""Genera archivos Word y Excel a partir del contenido que arma la IA."""

import re
from datetime import date
from io import BytesIO
from typing import Annotated, Literal

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import AfterValidator, BaseModel

# Ni Word, ni Excel, ni Postgres aceptan estos caracteres.
_FORBIDDEN = re.compile("[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]")
_NUMBER = re.compile(r"-?(0|[1-9]\d{0,14})(\.\d+)?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

HEADER_COLOR = "EFECE4"
MAX_COLUMN_WIDTH = 60

Text = Annotated[str, AfterValidator(lambda text: _FORBIDDEN.sub("", text).strip())]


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


class GeneratedFile(BaseModel):
    """Lo que se guarda. `labels` dice a qué documento corresponde cada número citado."""

    content: ExcelContent | WordContent
    labels: dict[int, str]

    @property
    def extension(self) -> str:
        return "xlsx" if isinstance(self.content, ExcelContent) else "docx"

    @property
    def media_type(self) -> str:
        kind = "spreadsheetml.sheet" if self.extension == "xlsx" else "wordprocessingml.document"
        return f"application/vnd.openxmlformats-officedocument.{kind}"

    @property
    def filename(self) -> str:
        title = re.sub(r'[\\/:*?"<>|\s]+', " ", self.content.title)[:80].strip(" .")
        return f"{title or 'Archivo'}.{self.extension}"

    def render(self) -> bytes:
        if isinstance(self.content, ExcelContent):
            return _render_excel(self.content, self.labels)
        return _render_word(self.content, self.labels)


def cited_numbers(content: ExcelContent | WordContent) -> list[int]:
    """Fragmentos citados, sin repetir. Vacío si no hay nada para poner en el archivo."""
    if isinstance(content, ExcelContent):
        parts = [row for sheet in content.sheets for row in sheet.rows if any(row.cells)]
    else:
        parts = [block for block in content.blocks if block.text or block.table]
    return list(dict.fromkeys(number for part in parts for number in part.sources))


def _render_excel(content: ExcelContent, labels: dict[int, str]) -> bytes:
    book = Workbook()
    book.remove(book.active)
    book.properties.creator = "RAG Empresas"
    for sheet in content.sheets:
        if not sheet.rows:
            continue
        name = re.sub(r"[\\/*?:\[\]]+", " ", sheet.name)[:28].strip(" '")
        worksheet = book.create_sheet(name or "Hoja")
        width = max(len(sheet.columns), *(len(row.cells) for row in sheet.rows))
        names = [column.name for column in sheet.columns]
        headers = names + [""] * (width - len(names)) + ["Fuente"]
        types = [column.type for column in sheet.columns] + ["text"] * (width - len(names))

        for index, header in enumerate(headers, start=1):
            cell = worksheet.cell(1, index)
            _write(cell, header, "text")
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor=HEADER_COLOR)
        for line, row in enumerate(sheet.rows, start=2):
            for index, text in enumerate(row.cells, start=1):
                _write(worksheet.cell(line, index), text, types[index - 1])
            _write(worksheet.cell(line, width + 1), _source_names(row.sources, labels), "text")

        last = len(sheet.rows) + 1
        for index, letter in enumerate(map(get_column_letter, range(1, width + 2))):
            values = [str(cell.value or "") for cell in worksheet[letter]]
            longest = max(len(line) for value in values for line in value.split("\n"))
            worksheet.column_dimensions[letter].width = min(longest + 3, MAX_COLUMN_WIDTH)
            if index < len(sheet.columns) and sheet.columns[index].total:
                _write_total(worksheet, index + 1, last)
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = f"A1:{get_column_letter(width + 1)}{last}"
    return _saved(book)


def _write(cell: Cell, text: str, kind: str) -> None:
    cell.alignment = Alignment(vertical="top", wrap_text=True)
    if kind in ("number", "money") and _NUMBER.fullmatch(text):
        cell.value = float(text) if "." in text else int(text)
        if kind == "money":
            cell.number_format = "#,##0.00"
        return
    if kind == "date" and _DATE.fullmatch(text):
        try:
            day = date.fromisoformat(text)
        except ValueError:
            pass
        else:
            if day.year >= 1900:  # Excel no maneja fechas anteriores.
                cell.value, cell.number_format = day, "DD/MM/YYYY"
                return
    if text:
        cell.value = text
        # Un documento podría traer una fórmula: siempre se escribe como texto.
        cell.data_type = "s"
        if text.startswith("="):
            cell.quotePrefix = True  # Para que siga siendo texto si alguien edita la celda.


def _write_total(worksheet, column: int, last: int) -> None:
    """Suma con una fórmula, y solo si todas las celdas son números: la IA no hace cuentas."""
    values = [worksheet.cell(line, column).value for line in range(2, last + 1)]
    numbers = [value for value in values if isinstance(value, int | float)]
    if not numbers or len(numbers) < sum(value is not None for value in values):
        return
    letter = get_column_letter(column)
    total = worksheet.cell(last + 1, column, f"=SUM({letter}2:{letter}{last})")
    total.number_format = worksheet.cell(2, column).number_format
    total.font = Font(bold=True)
    if column > 1 and worksheet.cell(last + 1, 1).value is None:
        worksheet.cell(last + 1, 1, "Total").font = Font(bold=True)


def _render_word(content: WordContent, labels: dict[int, str]) -> bytes:
    document = Document()
    document.core_properties.author = "RAG Empresas"
    document.core_properties.title = content.title[:255]
    for language in document.styles.element.iter(qn("w:lang")):
        language.set(qn("w:val"), "es-AR")  # Si no, Word marca todo como error de ortografía.

    references: dict[str, int] = {}

    def cite(paragraph, sources: list[int]) -> None:
        cited = dict.fromkeys(labels[n] for n in sources if n in labels)
        numbers = [references.setdefault(label, len(references) + 1) for label in cited]
        if numbers:
            run = paragraph.add_run(f" [{', '.join(map(str, numbers))}]")
            run.font.size = Pt(8)
            run.font.color.rgb = RGBColor(0x66, 0x63, 0x5B)

    document.add_heading(content.title, level=0)
    for block in content.blocks:
        if block.type == "table":
            if block.text:
                document.add_paragraph().add_run(block.text).bold = True
            if any(block.table):
                _add_table(document, block.table)
                cite(document.add_paragraph(), block.sources)
        elif block.text:
            if block.type == "heading":
                document.add_heading(block.text, level=1)
                continue
            style = "List Bullet" if block.type == "bullet" else None
            cite(document.add_paragraph(block.text, style=style), block.sources)
    if references:
        document.add_heading("Fuentes", level=1)
        for label, number in references.items():
            document.add_paragraph(f"[{number}] {label}")
    return _saved(document)


def _add_table(document, rows: list[list[str]]) -> None:
    width = max(map(len, rows))
    table = document.add_table(rows=len(rows), cols=width, style="Table Grid")
    for index, (row, texts) in enumerate(zip(table.rows, rows, strict=True)):
        for cell, text in zip(row.cells, texts):
            run = cell.paragraphs[0].add_run(text)
            if index == 0:
                run.bold = True
                shading = OxmlElement("w:shd")
                shading.set(qn("w:val"), "clear")
                shading.set(qn("w:fill"), HEADER_COLOR)
                cell._tc.get_or_add_tcPr().append(shading)
    # Si la tabla sigue en otra página, el encabezado se repite.
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))


def _source_names(sources: list[int], labels: dict[int, str]) -> str:
    return "\n".join(dict.fromkeys(labels[n] for n in sources if n in labels))


def _saved(file) -> bytes:
    output = BytesIO()
    file.save(output)
    return output.getvalue()
