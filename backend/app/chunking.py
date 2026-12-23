CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
SEPARATORS = ("\n\n", "\n", ". ", " ")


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


def without_overlap(previous: str, chunk: str, overlap: int = CHUNK_OVERLAP) -> str:
    """Quita del comienzo de `chunk` lo que ya estaba al final de `previous`."""
    for length in range(min(overlap, len(previous), len(chunk)), 0, -1):
        if previous.endswith(chunk[:length]):
            return chunk[length:].lstrip()
    return chunk
