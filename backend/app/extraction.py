import codecs
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

from app.office import check_unzipped_size, office_kind, read_csv, read_docx, read_pptx, read_xlsx
from app.pages import MAX_TEXT_CHARS, ExtractionError, Page, TooMuchText, clean

logger = logging.getLogger(__name__)

PDF = "application/pdf"
TXT = "text/plain"
PNG = "image/png"
JPEG = "image/jpeg"
WEBP = "image/webp"
CSV = "text/csv"
_OFFICE = "application/vnd.openxmlformats-officedocument"
DOCX = f"{_OFFICE}.wordprocessingml.document"
XLSX = f"{_OFFICE}.spreadsheetml.sheet"
PPTX = f"{_OFFICE}.presentationml.presentation"
IMAGE_FORMATS = {PNG: "PNG", JPEG: "JPEG", WEBP: "WEBP"}
OFFICE_READERS = {DOCX: read_docx, XLSX: read_xlsx, PPTX: read_pptx}
EXTENSIONS = {
    PDF: "pdf",
    TXT: "txt",
    CSV: "csv",
    DOCX: "docx",
    XLSX: "xlsx",
    PPTX: "pptx",
    PNG: "png",
    JPEG: "jpg",
    WEBP: "webp",
}
OLD_OFFICE = {"doc": "docx", "xls": "xlsx", "ppt": "pptx"}

MAX_OCR_PAGES = 50
OCR_WORKERS = 4
MAX_IMAGE_SIDE = 3000
MAX_IMAGE_PIXELS = 80_000_000

UTF16_BOMS = (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0"  # Office antiguo, o moderno con contraseña.

# Recibe el contenido de una imagen o de un PDF de una página, y su tipo.
Transcriber = Callable[[bytes, str], str]


def detect_type(filename: str, content: bytes) -> str | None:
    """Devuelve el tipo solo si la extensión coincide con el contenido."""
    extension = filename.lower().rpartition(".")[2]
    if extension == "pdf" and b"%PDF-" in content[:1024]:
        return PDF
    if extension in ("txt", "csv") and (
        content.startswith(UTF16_BOMS) or b"\x00" not in content
    ):
        return TXT if extension == "txt" else CSV
    if extension == "png" and content.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if extension in ("jpg", "jpeg") and content.startswith(b"\xff\xd8\xff"):
        return JPEG
    if extension == "webp" and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return WEBP
    if extension in ("docx", "xlsx", "pptx") and office_kind(content) == extension:
        return {"docx": DOCX, "xlsx": XLSX, "pptx": PPTX}[extension]
    return None


def rejection_reason(filename: str, content: bytes) -> str:
    """Qué decirle a quien subió un archivo que `detect_type` no reconoce."""
    extension = filename.lower().rpartition(".")[2]
    if modern := OLD_OFFICE.get(extension):
        return (
            f"El formato .{extension} es antiguo y no se puede leer."
            f" Abrilo y guardalo como .{modern}."
        )
    if extension in OLD_OFFICE.values() and content.startswith(OLE_SIGNATURE):
        return "El archivo está protegido con contraseña. Quitásela y volvé a subirlo."
    return (
        "Solo se aceptan archivos PDF, Word, Excel, PowerPoint, CSV, TXT, PNG, JPG y WEBP válidos"
    )


def extract_pages(content: bytes, mime_type: str, transcribe: Transcriber) -> list[Page]:
    if mime_type == PDF:
        pages = _extract_pdf(content, transcribe)
    elif mime_type == TXT:
        pages = [Page(clean(_decode(content)))]
    elif mime_type == CSV:
        pages = read_csv(_decode(content))
    elif mime_type in OFFICE_READERS:
        pages = _read_office(content, mime_type)
    elif mime_type in IMAGE_FORMATS:
        image = _prepare_image(content, mime_type)
        pages = [Page(clean(transcribe(image, JPEG)))]
    else:
        raise ExtractionError("Tipo de archivo no soportado.")

    pages = [page for page in pages if page.text]
    if not pages:
        raise ExtractionError("No se encontró texto en el archivo.")
    if sum(len(page.text) for page in pages) > MAX_TEXT_CHARS:
        raise TooMuchText
    return pages


def _read_office(content: bytes, mime_type: str) -> list[Page]:
    try:
        check_unzipped_size(content)
        return OFFICE_READERS[mime_type](content)
    except ExtractionError:
        raise
    except Exception as error:  # Cada biblioteca lanza tipos muy variados.
        logger.warning("No se pudo leer un archivo de Office", exc_info=True)
        raise ExtractionError("No se pudo leer el archivo. Puede estar dañado.") from error


def _extract_pdf(content: bytes, transcribe: Transcriber) -> list[Page]:
    texts, scanned = _read_pdf(content)
    if len(scanned) > MAX_OCR_PAGES:
        raise ExtractionError(
            f"El PDF tiene {len(scanned)} páginas escaneadas y el máximo es {MAX_OCR_PAGES}."
        )
    with ThreadPoolExecutor(OCR_WORKERS) as executor:
        transcripts = executor.map(lambda pdf: transcribe(pdf, PDF), scanned.values())
        for number, text in zip(scanned, transcripts, strict=True):
            texts[number] = clean(text)
    return [Page(text, number) for number, text in sorted(texts.items())]


def _read_pdf(content: bytes) -> tuple[dict[int, str], dict[int, bytes]]:
    """Separa el texto de cada página y, de las que no tienen, un PDF de esa sola página."""
    texts: dict[int, str] = {}
    scanned: dict[int, bytes] = {}
    try:
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("El PDF está protegido con contraseña.")
        for number, page in enumerate(reader.pages, start=1):
            if text := clean(page.extract_text()):
                texts[number] = text
                continue
            contents = page.get_contents()
            if contents is None or not contents.get_data().strip():
                continue  # Página en blanco.
            output = BytesIO()
            writer = PdfWriter()
            writer.add_page(page)
            writer.write(output)
            scanned[number] = output.getvalue()
    except ExtractionError:
        raise
    except Exception as error:  # pypdf lanza muchos tipos distintos con PDFs dañados.
        logger.warning("No se pudo leer un PDF", exc_info=True)
        raise ExtractionError("No se pudo leer el PDF. Puede estar dañado.") from error
    return texts, scanned


def _prepare_image(content: bytes, mime_type: str) -> bytes:
    """Endereza la foto, limita su tamaño y la convierte a JPEG."""
    try:
        with Image.open(BytesIO(content), formats=[IMAGE_FORMATS[mime_type]]) as image:
            # Se revisa antes de decodificar, para no agotar la memoria.
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ExtractionError("La imagen tiene demasiada resolución.")
            image = ImageOps.exif_transpose(image).convert("RGBA")
            image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
            # Fondo blanco: si no, el texto negro sobre transparente se pierde.
            canvas = Image.new("RGB", image.size, "white")
            canvas.paste(image, mask=image.getchannel("A"))
            output = BytesIO()
            canvas.save(output, "JPEG", quality=90)
            return output.getvalue()
    except ExtractionError:
        raise
    except Exception as error:  # Pillow también lanza tipos muy variados.
        logger.warning("No se pudo leer una imagen", exc_info=True)
        raise ExtractionError("No se pudo leer la imagen. Puede estar dañada.") from error


def _decode(content: bytes) -> str:
    if content.startswith(UTF16_BOMS):
        return content.decode("utf-16", errors="replace")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", errors="replace")
