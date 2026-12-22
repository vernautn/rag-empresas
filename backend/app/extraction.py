import codecs
import logging
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

logger = logging.getLogger(__name__)

PDF = "application/pdf"
TXT = "text/plain"
PNG = "image/png"
JPEG = "image/jpeg"
WEBP = "image/webp"
IMAGE_FORMATS = {PNG: "PNG", JPEG: "JPEG", WEBP: "WEBP"}
EXTENSIONS = {PDF: "pdf", TXT: "txt", PNG: "png", JPEG: "jpg", WEBP: "webp"}

MAX_OCR_PAGES = 50
OCR_WORKERS = 4
MAX_IMAGE_SIDE = 3000
MAX_IMAGE_PIXELS = 80_000_000

UTF16_BOMS = (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)

# Recibe el contenido de una imagen o de un PDF de una página, y su tipo.
Transcriber = Callable[[bytes, str], str]


class ExtractionError(Exception):
    """Error cuyo mensaje se le puede mostrar al usuario."""


@dataclass(frozen=True)
class Page:
    text: str
    number: int | None = None


def detect_type(filename: str, content: bytes) -> str | None:
    """Devuelve el tipo solo si la extensión coincide con el contenido."""
    extension = filename.lower().rpartition(".")[2]
    if extension == "pdf" and b"%PDF-" in content[:1024]:
        return PDF
    if extension == "txt" and (content.startswith(UTF16_BOMS) or b"\x00" not in content):
        return TXT
    if extension == "png" and content.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if extension in ("jpg", "jpeg") and content.startswith(b"\xff\xd8\xff"):
        return JPEG
    if extension == "webp" and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return WEBP
    return None


def extract_pages(content: bytes, mime_type: str, transcribe: Transcriber) -> list[Page]:
    if mime_type == PDF:
        pages = _extract_pdf(content, transcribe)
    elif mime_type == TXT:
        pages = [Page(_clean(_decode(content)))]
    elif mime_type in IMAGE_FORMATS:
        image = _prepare_image(content, mime_type)
        pages = [Page(_clean(transcribe(image, JPEG)))]
    else:
        raise ExtractionError("Tipo de archivo no soportado.")

    pages = [page for page in pages if page.text]
    if not pages:
        raise ExtractionError("No se encontró texto en el archivo.")
    return pages


def _extract_pdf(content: bytes, transcribe: Transcriber) -> list[Page]:
    texts, scanned = _read_pdf(content)
    if len(scanned) > MAX_OCR_PAGES:
        raise ExtractionError(
            f"El PDF tiene {len(scanned)} páginas escaneadas y el máximo es {MAX_OCR_PAGES}."
        )
    with ThreadPoolExecutor(OCR_WORKERS) as executor:
        transcripts = executor.map(lambda pdf: transcribe(pdf, PDF), scanned.values())
        for number, text in zip(scanned, transcripts, strict=True):
            texts[number] = _clean(text)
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
            if text := _clean(page.extract_text()):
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


def _clean(text: str) -> str:
    # Postgres no acepta NUL, y los surrogates sueltos no se pueden codificar en UTF-8.
    text = text.replace("\x00", "").encode("utf-8", errors="ignore").decode("utf-8")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[^\S\n]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
