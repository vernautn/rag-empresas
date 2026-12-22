import codecs
import logging
import re
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader

logger = logging.getLogger(__name__)

PDF = "application/pdf"
TXT = "text/plain"

UTF16_BOMS = (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)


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
    return None


def extract_pages(content: bytes, mime_type: str) -> list[Page]:
    if mime_type == PDF:
        pages = _extract_pdf(content)
        empty_message = "El PDF no tiene texto. Si es un escaneo, todavía no está soportado."
    elif mime_type == TXT:
        pages = [Page(_clean(_decode(content)))]
        empty_message = "El archivo no tiene texto."
    else:
        raise ExtractionError("Tipo de archivo no soportado.")

    pages = [page for page in pages if page.text]
    if not pages:
        raise ExtractionError(empty_message)
    return pages


def _extract_pdf(content: bytes) -> list[Page]:
    try:
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("El PDF está protegido con contraseña.")
        return [
            Page(_clean(page.extract_text()), number)
            for number, page in enumerate(reader.pages, start=1)
        ]
    except ExtractionError:
        raise
    except Exception as error:  # pypdf lanza muchos tipos distintos con PDFs dañados.
        logger.warning("No se pudo leer un PDF", exc_info=True)
        raise ExtractionError("No se pudo leer el PDF. Puede estar dañado.") from error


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
