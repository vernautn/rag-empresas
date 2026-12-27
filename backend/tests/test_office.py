from datetime import date, datetime
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from openpyxl import Workbook
from openpyxl.drawing.image import Image
from pptx import Presentation
from pptx.util import Inches

from app import office, pages
from app.chunking import split_page, without_overlap
from app.extraction import (
    CSV,
    DOCX,
    OLE_SIGNATURE,
    PPTX,
    XLSX,
    detect_type,
    extract_pages,
    read_file,
    rejection_reason,
)
from app.pages import ExtractionError, Page
from tests.helpers import make_image


def no_ocr(_content: bytes, _mime_type: str) -> str:
    raise AssertionError("no debería usar OCR")


def saved(file) -> bytes:
    output = BytesIO()
    file.save(output)
    return output.getvalue()


def make_xlsx(*rows: list, title: str = "Ventas") -> bytes:
    book = Workbook()
    book.active.title = title
    for row in rows:
        book.active.append(row)
    return saved(book)


def test_word_keeps_reading_order_and_everything_visible() -> None:
    document = Document()
    document.sections[0].header.paragraphs[0].text = "Distribuidora Mitre"
    document.add_paragraph("Primero")
    table = document.add_table(rows=2, cols=2)
    for cell, text in zip(table._cells, ("Plazo", "Canon", "24 meses", "$ 350.000"), strict=True):
        cell.text = text
    # Un control de contenido y un texto borrado con control de cambios.
    document.element.body.insert(
        2,
        parse_xml(
            f"<w:sdt {nsdecls('w')}><w:sdtContent><w:p><w:r><w:t>En un control</w:t></w:r>"
            "<w:del><w:r><w:delText>borrado</w:delText></w:r></w:del></w:p></w:sdtContent></w:sdt>"
        ),
    )
    document.add_paragraph("Último")
    content = saved(document)

    assert detect_type("Contrato.DOCX", content) == DOCX
    (page,) = extract_pages(content, DOCX, no_ocr)
    assert page.text.splitlines() == [
        "Distribuidora Mitre",
        "",
        "Primero",
        "Plazo | Canon",
        "24 meses | $ 350.000",
        "En un control",
        "Último",
    ]


def test_powerpoint_reads_each_slide_with_its_notes() -> None:
    presentation = Presentation()
    first = presentation.slides.add_slide(presentation.slide_layouts[5])
    first.shapes.title.text = "Resultados"
    group = first.shapes.add_group_shape()
    group.shapes.add_textbox(0, 0, Inches(1), Inches(1)).text_frame.text = "Agrupado"
    first.notes_slide.notes_text_frame.text = "Mencionar noviembre"
    hidden = presentation.slides.add_slide(presentation.slide_layouts[5])
    hidden.shapes.title.text = "Oculta"
    hidden.element.set("show", "0")
    last = presentation.slides.add_slide(presentation.slide_layouts[6])
    table = last.shapes.add_table(1, 2, 0, 0, Inches(2), Inches(1)).table
    table.cell(0, 0).text, table.cell(0, 1).text = "Zona", "Norte"
    content = saved(presentation)

    assert detect_type("a.pptx", content) == PPTX
    assert extract_pages(content, PPTX, no_ocr) == [
        Page("Resultados\nAgrupado\n\nNotas: Mencionar noviembre", 1),
        Page("Zona | Norte", 3),
    ]


def test_excel_values_are_readable_and_hidden_sheets_are_skipped() -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Ventas"
    sheet.append(["Reporte de marzo"])
    sheet.append([])
    sheet.append(["Fecha", "Cliente", "Importe", "IVA", "Pagada"])
    sheet.append([date(2026, 3, 5), "Kiosco  Luna", 0.1 + 0.2, 0.21, True])
    sheet.append([datetime(2026, 3, 6, 15, 30), "Sur", 70930.0, None, False])
    sheet["D4"].number_format = "0%"
    book.create_sheet("Sueldos").append(["secreto"])
    book["Sueldos"].sheet_state = "hidden"
    content = saved(book)

    assert detect_type("a.xlsx", content) == XLSX
    assert extract_pages(content, XLSX, no_ocr) == [
        Page(
            "2026-03-05 | Kiosco Luna | 0.3 | 21% | Sí\n2026-03-06 15:30 | Sur | 70930 | | No",
            head="Hoja: Ventas. Reporte de marzo\nColumnas: Fecha | Cliente | Importe | IVA | Pagada",
        )
    ]


def test_excel_without_column_names_keeps_every_row() -> None:
    content = make_xlsx(["Norte", 10], ["Sur", 20], title="Hoja1")
    assert extract_pages(content, XLSX, no_ocr) == [
        Page("Norte | 10\nSur | 20", head="Hoja: Hoja1")
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Cliente;Importe\nLuna;1.234,56\n\"Sur; SA\";2.000,00\n",
        "Cliente\tImporte\nLuna\t1.234,56\nSur; SA\t2.000,00\n",
    ],
)
def test_csv_finds_the_separator(text: str) -> None:
    content = text.encode("cp1252")
    assert detect_type("a.csv", content) == CSV
    assert extract_pages(content, CSV, no_ocr) == [
        Page("Luna | 1.234,56\nSur; SA | 2.000,00", head="Columnas: Cliente | Importe")
    ]


def test_table_chunks_repeat_the_header_and_rebuild_every_row() -> None:
    rows = [[f"Cliente {i % 7}", "x" * (i % 90), i] for i in range(300)]
    rows.insert(150, ["Cliente largo", "palabra " * 400, 1])
    (page,) = extract_pages(make_xlsx(["Cliente", "Detalle", "Número"], *rows), XLSX, no_ocr)
    chunks = split_page(page)

    assert all(chunk.startswith(f"{page.head}\n") and len(chunk) <= 1000 for chunk in chunks)
    parts = [chunks[0].removeprefix(f"{page.head}\n")]
    parts += [without_overlap(before, chunk) for before, chunk in zip(chunks, chunks[1:])]
    # Solo la fila larga queda en varios renglones.
    assert "\n".join(parts).split() == page.text.split()


def test_header_of_another_sheet_is_kept() -> None:
    before, after = "Hoja: A\nColumnas: X | Y\n1 | 2", "Hoja: B\nColumnas: X | Y\n3 | 4"
    assert without_overlap(before, after) == after
    assert without_overlap(before, "Hoja: A\nColumnas: X | Y\n1 | 2") == "1 | 2"


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("a.doc", OLE_SIGNATURE, "guardalo como .docx"),
        ("a.xlsx", OLE_SIGNATURE, "contraseña"),
        ("a.xlsx", b"no es un excel", "Solo se aceptan"),
    ],
)
def test_explains_why_a_file_is_rejected(name: str, content: bytes, message: str) -> None:
    assert detect_type(name, content) is None
    assert message in rejection_reason(name, content)


def test_the_extension_must_match_the_content() -> None:
    assert detect_type("a.docx", make_xlsx(["a", "b"])) is None


def test_damaged_and_oversized_files(monkeypatch: pytest.MonkeyPatch) -> None:
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "spreadsheetml.sheet.main+xml")
    assert detect_type("a.xlsx", output.getvalue()) == XLSX
    with pytest.raises(ExtractionError, match="dañado"):
        extract_pages(output.getvalue(), XLSX, no_ocr)

    content = make_xlsx(["a", "b"], ["c", "d"])
    monkeypatch.setattr(office, "MAX_TEXT_CHARS", 3)
    with pytest.raises(pages.TooMuchText):
        extract_pages(content, XLSX, no_ocr)
    monkeypatch.setattr(office, "MAX_UNZIPPED_BYTES", 100)
    with pytest.raises(ExtractionError, match="demasiado grande"):
        extract_pages(content, XLSX, no_ocr)


def test_counts_the_images_that_are_not_read() -> None:
    def image() -> BytesIO:  # De otro tamaño: Office guarda una sola vez las repetidas.
        sizes.append(len(sizes) + 100)
        return BytesIO(make_image(size=(sizes[-1], 100)))

    sizes: list[int] = []
    document = Document()
    document.add_paragraph("Con texto")
    assert read_file(saved(document), DOCX).unread_images == 0
    logo = image()
    document.sections[0].header.paragraphs[0].add_run().add_picture(logo)
    document.add_picture(image())
    document.add_picture(image())
    assert read_file(saved(document), DOCX).unread_images == 2

    deck = Presentation()
    repeated = image()
    for _ in range(3):
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        slide.shapes.title.text = "Con texto"
        slide.shapes.add_picture(repeated, 0, 0)
    slide.shapes.add_picture(image(), 0, 0)
    assert read_file(saved(deck), PPTX).unread_images == 2

    book = Workbook()
    book.active.append(["Con texto"])
    book.active.add_image(Image(image()), "C3")
    assert read_file(saved(book), XLSX).unread_images == 1
