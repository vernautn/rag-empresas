"""El texto completo de un documento, para buscar en él y comprobar qué dice."""

import re
from dataclasses import dataclass
from functools import cached_property

from supabase import Client

from app.chunking import without_overlap

PAGE_SIZE = 1000  # Máximo de filas que devuelve Supabase por consulta.
MIN_QUOTE = 5  # Letras. Algo más corto está en cualquier documento.
SENTENCE_END = re.compile(r"(?<=[.;!?])\s+|\s*\n\s*")
PAGE_NUMBER = re.compile(r"(p[áa]g(ina|\.)?\s*)?\d+\s*((de|/)\s*\d+)?", re.IGNORECASE)


@dataclass(frozen=True)
class Passage:
    """Algo que dice un documento, y entre qué letras está sin contar los espacios."""

    text: str
    start: int
    end: int
    fragment: dict

    def overlaps(self, other: "Passage") -> bool:
        return self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class WholeDocument:
    id: str
    filename: str
    fragments: list[dict]
    created_at: str = ""
    unread_images: int = 0
    first_page: int | None = None  # Sin estas dos, está entero.
    last_page: int | None = None

    @cached_property
    def text(self) -> str:
        return squash(" ".join(fragment["content"] for fragment in self.fragments))

    @property
    def pages(self) -> list[dict]:
        """El texto página por página, como se le manda a la IA."""
        pages: list[dict] = []
        for fragment in self.fragments:
            if not pages or pages[-1]["page"] != fragment["page_number"]:
                pages.append({"page": fragment["page_number"], "text": fragment["content"]})
            else:
                pages[-1]["text"] += f"\n{fragment['content']}"
        return pages

    @cached_property
    def sentences(self) -> list[Passage]:
        found, end = [], 0
        for fragment in self.fragments:
            for text in SENTENCE_END.split(fragment["content"]):
                start, end = end, end + len(squash(text))
                found.append(Passage(text, start, end, fragment))
        return found

    def find(self, quote: str) -> Passage | None:
        """None si no está tal cual."""
        wanted = squash(quote)
        start = self.text.find(wanted) if len(wanted) >= MIN_QUOTE else -1
        if start == -1:
            return None
        [first, *_] = (sentence for sentence in self.sentences if start < sentence.end)
        return Passage(quote, start, start + len(wanted), first.fragment)

    def missing_in(self, other: "WholeDocument") -> list[Passage]:
        """Las frases que el otro no dice en ningún lado."""
        there = other.text.casefold()
        return [
            sentence
            for sentence in self.sentences
            if sentence.end - sentence.start >= MIN_QUOTE
            and not PAGE_NUMBER.fullmatch(sentence.text)
            and squash(sentence.text).casefold() not in there
        ]


def read_chunks(supabase: Client, company_id: str, document_ids: list[str]) -> list[dict]:
    rows: list[dict] = []
    while len(rows) % PAGE_SIZE == 0:
        page = (
            supabase.table("document_chunks")
            .select("id, document_id, page_number, content")
            .eq("company_id", company_id)
            .in_("document_id", document_ids)
            .order("document_id")
            .order("chunk_index")
            .range(len(rows), len(rows) + PAGE_SIZE - 1)
            .execute()
            .data
        )
        if not page:
            break
        rows += page
    return rows


def in_reading_order(rows: list[dict], names: dict[str, str]) -> list[dict]:
    """Los fragmentos de esos documentos, sin lo que se repite de uno a otro."""
    # Los más relacionados con el pedido van primero; dentro de cada uno, en orden.
    position = {document_id: index for index, document_id in enumerate(names)}
    rows.sort(key=lambda row: position[row["document_id"]])
    fragments: list[dict] = []
    previous: dict | None = None
    for row in rows:
        text = row["content"]
        if previous and all(previous[k] == row[k] for k in ("document_id", "page_number")):
            # Lo repetido entre fragmentos haría aparecer dos veces la misma fila.
            text = without_overlap(previous["content"], text)
        previous = row
        if text:
            fragments.append(
                {
                    "chunk_id": row["id"],
                    "document_id": row["document_id"],
                    "filename": names[row["document_id"]],
                    "page_number": row["page_number"],
                    "content": text,
                }
            )
    return fragments


def squash(text: str) -> str:
    """Sin espacios ni renglones: en un PDF pueden caer en cualquier lado."""
    return re.sub(r"\s+", "", text)


def trim(quote: str) -> str:
    return " ".join(quote.split()).strip("«»“”\"'… ")
