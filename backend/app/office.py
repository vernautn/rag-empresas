"""Lee el texto de archivos de Word, Excel, PowerPoint y CSV."""

import csv
import re
from collections import Counter
from collections.abc import Sequence
from datetime import date, datetime, time
from decimal import Decimal
from io import BytesIO, StringIO
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.oxml.parser import parse_xml
from openpyxl import load_workbook
from pptx import Presentation

from app.pages import MAX_TEXT_CHARS, ExtractionError, Page, TooMuchText, clean

# Un archivo de pocos MB puede ocupar gigas al descomprimirse.
MAX_UNZIPPED_BYTES = 300 * 1024 * 1024
MAX_ZIP_ENTRIES = 20_000
ZIP_ENTRY = b"PK\x01\x02"  # Así empieza cada entrada en el índice de un zip.

# Qué usa el texto, cada diapositiva o cada hoja. Los dibujos propios de Office son .emf o .wmf.
IMAGE_LIST = re.compile(
    r"^(word/_rels/document\.xml|ppt/slides/_rels/.+|xl/drawings/_rels/.+)\.rels$"
)
IMAGE_USED = re.compile(rb'media/([^"/]+\.(?:png|jpe?g|gif|bmp|tiff?|webp))"', re.IGNORECASE)

HEADER_SEARCH_ROWS = 10
MAX_TITLE_CHARS = 200

# Formato, texto repetido para programas viejos, números de diapositiva y texto movido de lugar.
_SKIPPED = {"pPr", "rPr", "Fallback", "fld", "moveFrom"}


def office_kind(content: bytes) -> str | None:
    """Extensión que corresponde a lo que hay adentro del archivo, sin importar su nombre."""
    if content.count(ZIP_ENTRY) > MAX_ZIP_ENTRIES:
        return None  # Solo listar lo que tiene adentro ya llevaría mucha memoria.
    try:
        with ZipFile(BytesIO(content)) as archive:
            if "[Content_Types].xml" not in archive.namelist():
                return None
            if archive.getinfo("[Content_Types].xml").file_size > 5_000_000:
                return None
            types = archive.read("[Content_Types].xml")
    except (BadZipFile, NotImplementedError, OSError, RuntimeError, ValueError):
        return None
    for extension, kind in (
        ("docx", b"wordprocessingml.document.main+xml"),
        ("xlsx", b"spreadsheetml.sheet.main+xml"),
        ("pptx", b"presentationml.presentation.main+xml"),
    ):
        if kind in types:
            return extension
    return None


def check_unzipped_size(content: bytes) -> None:
    with ZipFile(BytesIO(content)) as archive:
        entries = archive.infolist()
        # zipfile nunca entrega más bytes que los declarados acá.
        if (
            len(entries) > MAX_ZIP_ENTRIES
            or sum(entry.file_size for entry in entries) > MAX_UNZIPPED_BYTES
        ):
            raise ExtractionError("El archivo es demasiado grande para leerlo.")


def count_images(content: bytes) -> int:
    """Las distintas que se usan en el contenido, sin las del encabezado ni las del diseño."""
    with ZipFile(BytesIO(content)) as archive:
        lists = [archive.read(name) for name in archive.namelist() if IMAGE_LIST.search(name)]
    return len({image for used in lists for image in IMAGE_USED.findall(used)})


def read_docx(content: bytes) -> list[Page]:
    main = Document(BytesIO(content)).part
    others: dict[str, list[str]] = {}
    for relation in main.rels.values():
        kind = relation.reltype.rpartition("/")[2]
        if kind in ("header", "footer", "footnotes", "endnotes") and not relation.is_external:
            others.setdefault(kind, []).append(_xml_text(parse_xml(relation.target_part.blob)))
    texts = [
        *others.get("header", []),
        _xml_text(main.element),
        *(text for kind in ("footnotes", "endnotes", "footer") for text in others.get(kind, [])),
    ]
    # Cada sección suele repetir el mismo encabezado.
    return [Page(clean("\n\n".join(dict.fromkeys(text.strip() for text in texts))))]


def read_pptx(content: bytes) -> list[Page]:
    pages = []
    for number, slide in enumerate(Presentation(BytesIO(content)).slides, start=1):
        if slide.element.get("show") in ("0", "false"):
            continue  # Oculta: quien la subió quizás no sabe que está.
        text = _xml_text(slide.shapes.element)
        notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        if notes is not None and notes.text.strip():
            text += f"\n\nNotas: {notes.text}"
        pages.append(Page(clean(text), number))
    return pages


def read_xlsx(content: bytes) -> list[Page]:
    book = load_workbook(BytesIO(content), read_only=True, data_only=True)
    pages = []
    size = 0
    try:
        for sheet in book.worksheets:
            if sheet.sheet_state != "visible":
                continue
            sheet.reset_dimensions()  # Algunos programas guardan mal el tamaño de la hoja.
            rows: list[list[str]] = []
            only_text: list[bool] = []
            for cells in sheet.iter_rows():
                row = [_cell_text(cell) for cell in cells]
                if not any(row):
                    continue
                rows.append(row)
                only_text.append(all(isinstance(c.value, str | None) for c in cells))
                size += sum(map(len, row))
                if size > MAX_TEXT_CHARS:
                    raise TooMuchText
            if rows:
                header = _find_header(rows, only_text)
                pages.append(_table_page(rows, header, f"Hoja: {sheet.title}"))
    finally:
        book.close()
    return pages


def read_csv(text: str) -> list[Page]:
    def parse(delimiter: str, source: str) -> list[list[str]]:
        reader = csv.reader(StringIO(source, newline=""), delimiter=delimiter)
        rows = ([" ".join(cell.split()) for cell in row] for row in reader)
        return [row for row in rows if any(row)]

    def regularity(delimiter: str) -> tuple[int, int]:
        """El separador correcto da varias columnas, y la misma cantidad en casi todas las filas."""
        widths = Counter(len(row) for row in parse(delimiter, sample) if len(row) > 1)
        if not widths:
            return 0, 0
        width, count = widths.most_common(1)[0]
        return count, width

    sample = "\n".join(text.splitlines()[:50])
    try:
        rows = parse(max(";,\t|", key=regularity), text)
    except csv.Error as error:
        raise ExtractionError("No se pudo leer el CSV. Puede estar dañado.") from error
    return [_table_page(rows, 0 if len(rows) > 1 else None, "")] if rows else []


def _xml_text(node) -> str:
    """Texto en orden de lectura. Word y PowerPoint usan los mismos nombres de etiquetas."""
    parts = []
    for child in node:
        if not isinstance(child.tag, str):
            continue  # Comentario.
        name = child.tag.rpartition("}")[2]
        if name == "t":
            parts.append(child.text or "")
        elif name == "tab":
            parts.append(" ")
        elif name in ("br", "cr"):
            parts.append("\n")
        elif name == "noBreakHyphen":
            parts.append("-")
        elif name == "p":
            parts.append(_xml_text(child) + "\n")
        elif name == "tr":
            cells = child.xpath(
                "./*[local-name()='tc']"
                " | ./*[local-name()='sdt']/*[local-name()='sdtContent']/*[local-name()='tc']"
            )
            parts.append(_join([" ".join(_xml_text(cell).split()) for cell in cells]) + "\n")
        elif name not in _SKIPPED:
            parts.append(_xml_text(child))
    return "".join(parts)


def _cell_text(cell) -> str:
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if isinstance(value, int | float):
        percent = "%" in (cell.number_format or "")
        # 15 cifras, como Excel: así 0.1 + 0.2 no aparece como 0.30000000000000004.
        number = Decimal(f"{value * 100 if percent else value:.15g}")
        return f"{number:f}" + ("%" if percent else "")
    if isinstance(value, datetime):
        day, hour = value.date(), value.time()
        return day.isoformat() if hour == time() else f"{day.isoformat()} {hour:%H:%M}"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return f"{value:%H:%M}"
    return " ".join(str(value).split())


def _find_header(rows: Sequence[list[str]], only_text: Sequence[bool]) -> int | None:
    """Primera fila que parece tener los nombres de las columnas: solo texto y casi completa."""
    filled = [sum(map(bool, row)) for row in rows]
    needed = max(2, 0.6 * max(filled))
    for index in range(min(HEADER_SEARCH_ROWS, len(rows) - 1)):
        if only_text[index] and filled[index] >= needed:
            return index
    return None


def _table_page(rows: list[list[str]], header: int | None, title: str) -> Page:
    head = [title] if title else []
    if header is not None:
        above, columns, rows = rows[:header], rows[header], rows[header + 1 :]
        # Un título arriba de la tabla ("Ventas de marzo") le da sentido a todas las filas.
        caption = " ".join(cell for row in above for cell in row if cell)
        if title and caption and len(caption) <= MAX_TITLE_CHARS:
            head = [f"{title}. {caption}"]
        else:
            rows = above + rows
        head.append(f"Columnas: {_join(columns)}")
    return Page(clean("\n".join(map(_join, rows))), head=clean("\n".join(head)))


def _join(cells: list[str]) -> str:
    last = max((index for index, cell in enumerate(cells, start=1) if cell), default=0)
    return " | ".join(cells[:last])
