"""Lo que comparten los lectores de cada tipo de archivo."""

import re
from dataclasses import dataclass

# Cerca de mil páginas. Cada fragmento cuesta una consulta a la IA.
MAX_TEXT_CHARS = 3_000_000


class ExtractionError(Exception):
    """Error cuyo mensaje se le puede mostrar al usuario."""


class TooMuchText(ExtractionError):
    def __init__(self) -> None:
        super().__init__("El archivo tiene demasiado texto. Dividilo en partes y subilas.")


@dataclass(frozen=True)
class Page:
    text: str
    number: int | None = None
    # Solo en tablas: el nombre de la hoja y las columnas, que se repiten en cada fragmento.
    head: str = ""


def page_label(filename: str, number: int | None) -> str:
    """"pág. 3", o "diapositiva 3" en un PowerPoint. Vacío si no tiene páginas."""
    unit = "diapositiva" if filename.lower().endswith(".pptx") else "pág."
    return f"{unit} {number}" if number else ""


def clean(text: str) -> str:
    # Postgres no acepta NUL, y los surrogates sueltos no se pueden codificar en UTF-8.
    text = text.replace("\x00", "").encode("utf-8", errors="ignore").decode("utf-8")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[^\S\n]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
