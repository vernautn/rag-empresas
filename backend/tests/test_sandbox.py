"""Archivos armados para tirar abajo el servidor. Cada uno se lee en su propio proceso, de verdad."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from docx import Document
from openpyxl import Workbook

from app import extraction, office, sandbox
from app.chunking import MAX_REPEATED_HEAD, split_page
from app.extraction import (
    DOCX,
    PDF,
    PNG,
    XLSX,
    detect_type,
    extract_pages,
    prepare_logo,
    read_file,
)
from app.pages import ExtractionError, Page, TooMuchText
from app.sandbox import isolated, read_isolated
from tests.helpers import make_image, make_pdf


def rebuilt(content: bytes, name: str, old: bytes, new: bytes) -> bytes:
    """El mismo archivo de Office, con un cambio en una de sus partes."""
    output = BytesIO()
    with ZipFile(BytesIO(content)) as source, ZipFile(output, "w", ZIP_DEFLATED) as target:
        for entry in source.namelist():
            data = source.read(entry)
            if entry == name:
                assert old in data
                data = data.replace(old, new, 1)
            target.writestr(entry, data)
    return output.getvalue()


def saved(file) -> bytes:
    output = BytesIO()
    file.save(output)
    return output.getvalue()


def test_reads_like_the_normal_reader() -> None:
    pdf = make_pdf("Hola", "Chau")
    assert read_isolated(pdf, PDF) == read_file(pdf, PDF)
    image = make_image()
    assert read_isolated(image, PNG) == read_file(image, PNG)
    assert isolated(prepare_logo, image, PNG) == prepare_logo(image, PNG)


def test_readable_errors_come_back() -> None:
    with pytest.raises(ExtractionError, match="dañado"):
        read_isolated(b"%PDF-1.4 roto", PDF)


def test_stops_a_file_that_exhausts_the_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "MAX_MEMORY_BYTES", 300 * 1024**2)
    document = Document()
    document.add_paragraph("Hola")
    # Pocos KB comprimidos que ocupan cerca de un giga al leerlos.
    bomb = rebuilt(saved(document), "word/document.xml", b"<w:p>", b"<w:p>" + b"<w:r/>" * 8_000_000)
    assert len(bomb) < 200_000
    with pytest.raises(ExtractionError):
        read_isolated(bomb, DOCX)


def test_stops_a_file_that_never_ends(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "MAX_SECONDS", 4)
    book = Workbook()
    book.active["A1"] = "Hola"
    # El lector recorre todas las filas vacías hasta llegar a la que dice ser.
    bomb = rebuilt(saved(book), "xl/worksheets/sheet1.xml", b'<row r="1"', b'<row r="999999999999"')
    with pytest.raises(ExtractionError, match="tarda demasiado|demasiado complejo"):
        read_isolated(bomb, XLSX)


def test_pages_sharing_a_heavy_image_do_not_multiply(monkeypatch: pytest.MonkeyPatch) -> None:
    scan = make_image("PDF")
    monkeypatch.setattr(extraction, "MAX_OCR_BYTES", len(scan) // 2)
    with pytest.raises(ExtractionError, match="demasiado pesadas"):
        read_file(scan, PDF)


def test_a_zip_with_too_many_entries_is_not_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    content = saved(Workbook())
    assert detect_type("a.xlsx", content) == XLSX
    monkeypatch.setattr(office, "MAX_ZIP_ENTRIES", 2)
    assert detect_type("a.xlsx", content) is None


def test_a_huge_header_is_not_repeated_in_every_chunk(monkeypatch: pytest.MonkeyPatch) -> None:
    columns = " | ".join(f"columna{i}" for i in range(3000))
    rows = "\n".join(f"fila{i}" for i in range(2000))
    page = Page(rows, head=f"Hoja: A\nColumnas: {columns}")
    chunks = split_page(page)

    assert max(map(len, chunks)) <= MAX_REPEATED_HEAD + 501
    words = {word for chunk in chunks for word in chunk.split()}
    assert set(rows.split()) <= words
    assert {f"columna{i}" for i in range(3000)} <= words  # No se pierde ningún nombre.

    monkeypatch.setattr(extraction, "MAX_TEXT_CHARS", 100)
    with pytest.raises(TooMuchText):
        extract_pages(b"", PDF, lambda *_: "", lambda *_: extraction.Reading([page]))
