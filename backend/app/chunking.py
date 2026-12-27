import re

from app.pages import Page

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
MAX_REPEATED_HEAD = 2000
SEPARATORS = ("\n\n", "\n", ". ", " ")

# Así empieza cada fragmento de una tabla: ver `Page.head`.
_TABLE_HEAD = re.compile(r"(Hoja: .*\n)?(Columnas: .*\n)?")


def split_page(page: Page) -> list[str]:
    return _split_table(page) if page.head else split_text(page.text)


def _split_table(page: Page) -> list[str]:
    """Corta entre filas y repite el encabezado, para que cada fragmento se entienda solo."""
    head, text = page.head, page.text
    if len(head) > MAX_REPEATED_HEAD:
        # Repetirlo entero multiplicaría el tamaño del documento: va completo una sola vez.
        head, text = head[:MAX_REPEATED_HEAD], f"{head}\n{text}"
    room = max(CHUNK_SIZE - len(head), CHUNK_SIZE // 2)
    groups: list[str] = []
    for row in text.split("\n"):
        # Una fila más larga que un fragmento se parte, sin repetir texto.
        for piece in split_text(row, room, overlap=0):
            if groups and len(groups[-1]) + len(piece) < room:
                groups[-1] += f"\n{piece}"
            else:
                groups.append(piece)
    return [f"{head}\n{group}" for group in groups]


def split_text(
    text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP
) -> list[str]:
    """Divide en fragmentos de hasta `size` caracteres, cortando donde sea más natural."""
    if not 0 <= overlap < size // 2:
        raise ValueError("overlap debe ser menor que la mitad de size")

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            for separator in SEPARATORS:
                cut = text.rfind(separator, start + size // 2, end)
                if cut != -1:
                    end = cut + len(separator)
                    break
        if chunk := text[start:end].strip():
            chunks.append(chunk)
        if end == len(text):
            break
        # El solapamiento empieza en una palabra entera, si hay una.
        start = end - overlap
        space = text.find(" ", start, end)
        if space != -1:
            start = space + 1
    return chunks


def without_head(chunk: str) -> str:
    """Un fragmento de una tabla, sin el encabezado que se repite en cada uno."""
    return chunk.removeprefix(_TABLE_HEAD.match(chunk).group())


def without_overlap(previous: str, chunk: str, overlap: int = CHUNK_OVERLAP) -> str:
    """Quita del comienzo de `chunk` lo que ya estaba en `previous`."""
    if head := _TABLE_HEAD.match(chunk).group():
        # Las filas de una tabla no se repiten entre fragmentos; el encabezado, sí.
        return chunk.removeprefix(head) if previous.startswith(head) else chunk
    for length in range(min(overlap, len(previous), len(chunk)), 0, -1):
        if previous.endswith(chunk[:length]):
            return chunk[length:].lstrip()
    return chunk
