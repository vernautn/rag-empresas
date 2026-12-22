from io import BytesIO

import pytest
from pypdf import PdfReader, PdfWriter

from app.chunking import split_text
from app.extraction import PDF, TXT, ExtractionError, Page, detect_type, extract_pages
from tests.helpers import make_pdf


def encrypt(pdf: bytes, user_password: str) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(BytesIO(pdf)))
    writer.encrypt(user_password, "owner", algorithm="AES-256")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_txt_encodings(encoding: str) -> None:
    content = "Año  fiscal\r\ncañón".encode(encoding)
    assert detect_type("notas.TXT", content) == TXT
    assert extract_pages(content, TXT) == [Page("Año fiscal\ncañón")]


def test_pdf_keeps_page_numbers_and_skips_empty_pages() -> None:
    pages = extract_pages(make_pdf("Primera", "", "Tercera"), PDF)
    assert pages == [Page("Primera", 1), Page("Tercera", 3)]


def test_pdf_with_only_owner_password_is_readable() -> None:
    assert extract_pages(encrypt(make_pdf("Hola"), ""), PDF) == [Page("Hola", 1)]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (make_pdf(""), "no tiene texto"),
        (b"%PDF-1.4 roto", "dañado"),
        (encrypt(make_pdf("Hola"), "secreta"), "contraseña"),
    ],
)
def test_unreadable_pdfs(content: bytes, message: str) -> None:
    with pytest.raises(ExtractionError, match=message):
        extract_pages(content, PDF)


@pytest.mark.parametrize(
    ("filename", "content"),
    [("a.pdf", b"hola"), ("a.txt", b"\x00\x01"), ("a.exe", b"hola"), ("pdf", b"hola")],
)
def test_rejects_mismatched_types(filename: str, content: bytes) -> None:
    assert detect_type(filename, content) is None


def test_split_text_covers_everything_with_overlap() -> None:
    words = [f"palabra{i}" for i in range(1000)]
    chunks = split_text(" ".join(words))

    assert all(len(chunk) <= 1000 for chunk in chunks)
    assert {word for chunk in chunks for word in chunk.split()} == set(words)
    for previous, current in zip(chunks, chunks[1:]):
        assert current.split()[0] in previous.split()


def test_split_text_edge_cases() -> None:
    assert split_text("") == []
    assert split_text("corto") == ["corto"]
    assert max(map(len, split_text("x" * 5000))) == 1000
