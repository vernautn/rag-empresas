import codecs
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from io import BytesIO

from PIL import Image, ImageOps
from pypdf import PageObject, PdfReader, PdfWriter

from app.office import check_unzipped_size, count_images, office_kind, read_csv, read_docx, read_pptx, read_xlsx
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
MIN_IMAGE_SIDE = 100  # Más chicas son íconos, líneas o viñetas: en puntos de la imagen.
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
# Muchas páginas pueden usar la misma imagen, y cada una se lleva su copia.
MAX_OCR_BYTES = 60 * 1024 * 1024
OCR_WORKERS = 4
MAX_IMAGE_SIDE = 3000
MAX_IMAGE_PIXELS = 80_000_000
MAX_LOGO_SIDE = 1200

UTF16_BOMS = (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0"  # Office antiguo, o moderno con contraseña.

# Recibe el contenido de una imagen o de un PDF de una página, y su tipo.
Transcriber = Callable[[bytes, str], str]


@dataclass(frozen=True)
class Reading:
    """Lo que se pudo leer sin la IA, y lo que falta pasar por OCR."""

    pages: list[Page]
    scans: dict[int | None, bytes] = field(default_factory=dict)  # Por número de página.
    scan_type: str = PDF
    unread_images: int = 0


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


def extract_pages(
    content: bytes,
    mime_type: str,
    transcribe: Transcriber,
    read: Callable[[bytes, str], Reading] | None = None,
) -> list[Page]:
    """`read` es quien abre el archivo: por defecto, `read_file`."""
    reading = (read or read_file)(content, mime_type)
    with ThreadPoolExecutor(OCR_WORKERS) as executor:
        texts = executor.map(
            lambda scan: transcribe(scan, reading.scan_type), reading.scans.values()
        )
        scanned = [
            Page(clean(text), number)
            for number, text in zip(reading.scans, texts, strict=True)
        ]
    pages = [page for page in reading.pages + scanned if page.text]
    if not pages:
        raise ExtractionError("No se encontró texto en el archivo.")
    _check_length(pages)
    return sorted(pages, key=lambda page: page.number or 0)


def read_file(content: bytes, mime_type: str) -> Reading:
    """Abre el archivo. Puede agotar la memoria: el servidor usa `app.sandbox`."""
    if mime_type == PDF:
        return _read_pdf(content)
    if mime_type in IMAGE_FORMATS:
        return Reading([], {None: _prepare_image(content, mime_type)}, JPEG)
    if mime_type == TXT:
        pages = [Page(clean(_decode(content)))]
    elif mime_type == CSV:
        pages = read_csv(_decode(content))
    elif mime_type in OFFICE_READERS:
        pages = _read_office(content, mime_type)
    else:
        raise ExtractionError("Tipo de archivo no soportado.")
    _check_length(pages)
    images = count_images(content) if mime_type in OFFICE_READERS else 0
    return Reading(pages, unread_images=images)


def _check_length(pages: list[Page]) -> None:
    if sum(len(page.head) + len(page.text) for page in pages) > MAX_TEXT_CHARS:
        raise TooMuchText


def _read_office(content: bytes, mime_type: str) -> list[Page]:
    try:
        check_unzipped_size(content)
        return OFFICE_READERS[mime_type](content)
    except ExtractionError:
        raise
    except Exception as error:  # Cada biblioteca lanza tipos muy variados.
        logger.warning("No se pudo leer un archivo de Office", exc_info=True)
        raise ExtractionError("No se pudo leer el archivo. Puede estar dañado.") from error


def _read_pdf(content: bytes) -> Reading:
    """Separa el texto de cada página y, de las que no tienen, un PDF de esa sola página."""
    pages: list[Page] = []
    scans: dict[int | None, bytes] = {}
    scanned = 0
    images: set[object] = set()  # Una que se repite, como el logo en cada página, cuenta una vez.
    try:
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("El PDF está protegido con contraseña.")
        for number, page in enumerate(reader.pages, start=1):
            if text := clean(page.extract_text()):
                pages.append(Page(text, number))
                images |= _images_in(page)
                continue
            contents = page.get_contents()
            if contents is None or not contents.get_data().strip():
                continue  # Página en blanco.
            scanned += 1
            if scanned > MAX_OCR_PAGES:
                continue  # Ya no se va a leer: solo se cuentan, para decir cuántas son.
            output = BytesIO()
            writer = PdfWriter()
            writer.add_page(page)
            writer.write(output)
            scans[number] = output.getvalue()
            if sum(map(len, scans.values())) > MAX_OCR_BYTES:
                raise ExtractionError("Las páginas escaneadas del PDF son demasiado pesadas.")
    except ExtractionError:
        raise
    except Exception as error:  # pypdf lanza muchos tipos distintos con PDFs dañados.
        logger.warning("No se pudo leer un PDF", exc_info=True)
        raise ExtractionError("No se pudo leer el PDF. Puede estar dañado.") from error
    if scanned > MAX_OCR_PAGES:
        raise ExtractionError(
            f"El PDF tiene {scanned} páginas escaneadas y el máximo es {MAX_OCR_PAGES}."
        )
    _check_length(pages)
    return Reading(pages, scans, unread_images=len(images))


def _images_in(page: PageObject) -> set[object]:
    """Las imágenes de una página que ya tiene texto, así que no pasa por OCR."""
    resources = page.get("/Resources")
    objects = resources.get_object().get("/XObject") if resources else None
    found = set()
    for name, reference in (objects.get_object().items() if objects else ()):
        image = reference.get_object()
        sides = image.get("/Width", 0), image.get("/Height", 0)
        if image.get("/Subtype") == "/Image" and min(sides) >= MIN_IMAGE_SIDE:
            found.add(getattr(reference, "idnum", None) or (page.page_number, name))
    return found


def _prepare_image(content: bytes, mime_type: str) -> bytes:
    """Endereza la foto, limita su tamaño y la convierte a JPEG."""
    image = _open_image(content, mime_type, MAX_IMAGE_SIDE)
    # Fondo blanco: si no, el texto negro sobre transparente se pierde.
    canvas = Image.new("RGB", image.size, "white")
    canvas.paste(image, mask=image.getchannel("A"))
    output = BytesIO()
    canvas.save(output, "JPEG", quality=90)
    return output.getvalue()


def prepare_logo(content: bytes, mime_type: str) -> bytes:
    """Una imagen nueva, en PNG y con sus partes transparentes. También se usa en `app.sandbox`."""
    output = BytesIO()
    _open_image(content, mime_type, MAX_LOGO_SIDE).save(output, "PNG")
    return output.getvalue()


def _open_image(content: bytes, mime_type: str, max_side: int) -> Image.Image:
    try:
        with Image.open(BytesIO(content), formats=[IMAGE_FORMATS[mime_type]]) as image:
            # Se revisa antes de decodificar, para no agotar la memoria.
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ExtractionError("La imagen tiene demasiada resolución.")
            ImageOps.exif_transpose(image, in_place=True)
            plain = image.convert("RGBA")
            plain.thumbnail((max_side, max_side))
            plain.info.clear()  # Ahí vienen los datos de la cámara, y se guardarían.
            return plain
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
