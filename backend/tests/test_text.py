from io import BytesIO

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject

from app import extraction
from app.chunking import split_text
from app.extraction import (
    JPEG,
    PDF,
    PNG,
    TXT,
    WEBP,
    ExtractionError,
    Page,
    detect_type,
    extract_pages,
    read_file,
)
from tests.helpers import make_image, make_pdf


def no_ocr(_content: bytes, _mime_type: str) -> str:
    raise AssertionError("no debería usar OCR")


def merge(*pdfs: bytes) -> bytes:
    writer = PdfWriter()
    for pdf in pdfs:
        writer.append(BytesIO(pdf))
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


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
    assert extract_pages(content, TXT, no_ocr) == [Page("Año fiscal\ncañón")]


def test_pdf_keeps_page_numbers_and_skips_empty_pages() -> None:
    pages = extract_pages(make_pdf("Primera", "", "Tercera"), PDF, no_ocr)
    assert pages == [Page("Primera", 1), Page("Tercera", 3)]


def test_pdf_with_only_owner_password_is_readable() -> None:
    assert extract_pages(encrypt(make_pdf("Hola"), ""), PDF, no_ocr) == [Page("Hola", 1)]


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (make_pdf(""), "No se encontró texto"),
        (b"%PDF-1.4 roto", "dañado"),
        (encrypt(make_pdf("Hola"), "secreta"), "contraseña"),
    ],
)
def test_unreadable_pdfs(content: bytes, message: str) -> None:
    with pytest.raises(ExtractionError, match=message):
        extract_pages(content, PDF, no_ocr)


@pytest.mark.parametrize(
    ("filename", "content"),
    [("a.pdf", b"hola"), ("a.txt", b"\x00\x01"), ("a.exe", b"hola"), ("pdf", b"hola"), ("a.png", make_image("JPEG"))],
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


def test_ocr_only_on_scanned_pages_and_in_order() -> None:
    small, large = make_image("PDF"), make_image("PDF", (400, 200))
    pdf = merge(small, make_pdf("Digital"), large)

    def transcribe(content: bytes, mime_type: str) -> str:
        assert mime_type == PDF
        pages = PdfReader(BytesIO(content)).pages
        assert len(pages) == 1
        return "grande" if pages[0].mediabox.width > 100 else "chica"

    assert extract_pages(pdf, PDF, transcribe) == [
        Page("chica", 1),
        Page("Digital", 2),
        Page("grande", 3),
    ]


def test_limits_scanned_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extraction, "MAX_OCR_PAGES", 1)
    with pytest.raises(ExtractionError, match="2 páginas escaneadas"):
        extract_pages(merge(make_image("PDF"), make_image("PDF")), PDF, no_ocr)


@pytest.mark.parametrize(
    ("name", "image_format", "mime_type"),
    [("a.png", "PNG", PNG), ("a.jpg", "JPEG", JPEG), ("a.webp", "WEBP", WEBP)],
)
def test_images_are_detected_and_converted(
    name: str, image_format: str, mime_type: str
) -> None:
    content = make_image(image_format)
    seen: list[str | None] = []

    def transcribe(image: bytes, sent_type: str) -> str:
        seen.extend([sent_type, Image.open(BytesIO(image)).format])
        return " Hola "

    assert detect_type(name, content) == mime_type
    assert extract_pages(content, mime_type, transcribe) == [Page("Hola")]
    assert seen == [JPEG, "JPEG"]


def test_photos_are_rotated_and_resized() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # La cámara estaba girada 90 grados.
    sizes: list[tuple[int, int]] = []

    def transcribe(image: bytes, _mime_type: str) -> str:
        sizes.append(Image.open(BytesIO(image)).size)
        return "Hola"

    extract_pages(make_image("JPEG", (6000, 3000), exif=exif), JPEG, transcribe)
    assert sizes == [(1500, 3000)]


def test_unreadable_images(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ExtractionError, match="dañada"):
        extract_pages(b"\x89PNG\r\n\x1a\nroto", PNG, no_ocr)
    monkeypatch.setattr(extraction, "MAX_IMAGE_PIXELS", 10)
    with pytest.raises(ExtractionError, match="resolución"):
        extract_pages(make_image(), PNG, no_ocr)


def test_counts_the_images_that_are_not_read() -> None:
    """En una página con texto, las imágenes no pasan por OCR. En una escaneada, sí."""

    def with_images(*sizes: tuple[int, int]) -> PdfReader:
        writer = PdfWriter(BytesIO(make_pdf("Con texto", "Con más texto")))
        images = [
            PdfReader(BytesIO(make_image("PDF", size))).pages[0]["/Resources"]["/XObject"]
            for size in sizes
        ]
        objects = DictionaryObject()
        for number, found in enumerate(images):
            [image] = found.values()
            copy = image.get_object().clone(writer)
            objects[NameObject(f"/I{number}")] = writer._add_object(copy)
        for page in writer.pages:  # Como un logo: la misma en las dos.
            page["/Resources"][NameObject("/XObject")] = objects
        output = BytesIO()
        writer.write(output)
        return output.getvalue()

    assert read_file(make_pdf("Con texto"), PDF).unread_images == 0
    assert read_file(with_images((200, 200), (100, 300), (99, 900)), PDF).unread_images == 2
    scanned = merge(make_pdf("Con texto"), make_image("PDF", (300, 300)))
    reading = read_file(scanned, PDF)
    assert (list(reading.scans), reading.unread_images) == ([2], 0)
