"""Resume un documento o compara dos. Los lee enteros, y no solo lo más parecido a una pregunta."""

from collections.abc import Iterable
from dataclasses import dataclass
from math import ceil
from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator
from supabase import Client

from app.ai import AIDep, AIError, Change, GeminiAI, Overview
from app.auth import Membership, MembershipDep, SupabaseDep, open_to_visitors
from app.chunking import without_head
from app.conversations import SavedExchange, require_conversation, save_exchange
from app.documents import current_documents
from app.file_requests import MAX_SHOWN_SOURCES
from app.limits import DemoQuestion
from app.pages import page_label
from app.streaming import OnText, stream
from app.usage import quota, recorded
from app.whole_documents import Passage, WholeDocument, in_reading_order, squash, trim

router = APIRouter(prefix="/companies/{company_id}/readings", tags=["lecturas"])

MAX_CHARS = 400_000  # Por pedido, entre los dos si es una comparación.
CHARS_PER_PAGE = 3_000  # Para calcular cuántas páginas serían, en lo que no las tiene.
MAX_LISTED = 20

type Task = Literal["summary", "comparison"]


class Choice(BaseModel):
    document_id: UUID
    # Las dos o ninguna. Sin ellas, el documento entero.
    first_page: Annotated[int, Field(ge=1, le=100_000)] | None = None
    last_page: Annotated[int, Field(ge=1, le=100_000)] | None = None

    @model_validator(mode="after")
    def check_range(self) -> Self:
        if (self.first_page is None) != (self.last_page is None):
            raise ValueError("Falta la primera o la última página")
        if self.first_page and self.first_page > self.last_page:
            raise ValueError("La primera página no puede ser mayor que la última")
        return self


class ReadingRequest(BaseModel):
    """Con un documento lo resume, y con dos los compara."""

    documents: Annotated[list[Choice], Field(min_length=1, max_length=2)]
    conversation_id: UUID | None = None  # Sin este dato, empieza un chat nuevo.


class ReadingsLeft(BaseModel):
    left: int
    quota: int


class LongDocument(BaseModel):
    document_id: UUID
    filename: str
    pages: int | None  # Nulo si no tiene páginas numeradas: no se puede elegir una parte.


class LongReading(BaseModel):
    readable: int  # Cuántas páginas entran, entre todos.
    documents: list[LongDocument]


class TooLong(HTTPException):
    """No se leyó nada ni se descontó: falta que la persona elija qué páginas."""

    def __init__(self, message: str, reading: LongReading) -> None:
        super().__init__(413, message)
        self.reading = reading


@dataclass(frozen=True)
class ReadingAnswer:
    answer: str
    sources: list[dict]


class _Writer:
    """Lo que se va mostrando es, letra por letra, lo que después se guarda."""

    def __init__(self, on_text: OnText | None) -> None:
        self.text = ""
        self._on_text = on_text

    def add(self, text: str) -> None:
        text = text.replace("\x00", "")
        self.text += text
        if self._on_text:
            self._on_text(text)


@router.get("", response_model=ReadingsLeft)
def get_readings_left(membership: MembershipDep, supabase: SupabaseDep) -> dict:
    """A diferencia del resto del uso, lo ve cualquiera de la empresa: es quien elige gastarlo."""
    rows = supabase.rpc("get_usage", {"p_company_id": membership.company_id}).execute().data
    [limit] = [row for row in rows if row["kind"] == "readings"]
    return {"left": max(limit["quota"] - limit["used"], 0), "quota": limit["quota"]}


@router.post("/stream", dependencies=[DemoQuestion])
@open_to_visitors
async def stream_reading(
    body: ReadingRequest, membership: MembershipDep, supabase: SupabaseDep, ai: AIDep
) -> StreamingResponse:
    """Llega a medida que se escribe y se guarda en el chat, como una pregunta."""

    def work(on_text: OnText) -> SavedExchange:
        if body.conversation_id:
            require_conversation(supabase, membership, body.conversation_id)
        documents = read_documents(supabase, membership, body.documents)
        try:
            result = answer_reading(supabase, ai, membership, documents, on_text)
        except AIError as error:
            raise HTTPException(503 if error.temporary else 502, str(error)) from error
        ids = [document.id for document in documents]
        exchange = save_exchange(
            supabase,
            membership,
            body.conversation_id,
            _request_text(documents),
            result.answer,
            result.sources,
            set(ids),
            ids,
        )
        if exchange is None:
            raise HTTPException(404, "Este chat se borró mientras se leía el documento")
        return SavedExchange.model_validate(exchange)

    return await stream(membership.user_id, work)


def read_documents(
    supabase: Client, membership: Membership, choices: Iterable[Choice]
) -> list[WholeDocument]:
    """Del más viejo al más nuevo, y comprobando que no falte nada. Todavía no gasta."""
    rows = []
    for choice in choices:
        current = current_documents(supabase, membership, [str(choice.document_id)])
        params = {
            "p_company_id": membership.company_id,
            "p_user_id": membership.user_id,
            "p_document_id": current[0] if current else str(choice.document_id),
            "p_first_page": choice.first_page,
            "p_last_page": choice.last_page,
            "p_max_chars": MAX_CHARS,
        }
        found = supabase.rpc("read_whole_document", params).execute().data
        if not found:
            raise HTTPException(404, "Documento no encontrado")
        rows.append(found[0] | {"first_page": choice.first_page, "last_page": choice.last_page})
    if len({row["document_id"] for row in rows}) < len(rows):
        raise HTTPException(422, "Elegí dos documentos distintos")
    if sum(row["char_count"] for row in rows) > MAX_CHARS:
        raise _too_long(rows)
    if not all(row["char_count"] for row in rows):
        raise HTTPException(422, "Esas páginas no existen o no tienen texto")
    return sorted(map(_check_whole, rows), key=lambda document: document.created_at)


def answer_reading(
    supabase: Client,
    ai: GeminiAI,
    membership: Membership,
    documents: list[WholeDocument],
    on_text: OnText | None,
) -> ReadingAnswer:
    writer = _Writer(on_text)
    if len(documents) == 2 and documents[0].text == documents[1].text:
        writer.add("No hay diferencias: los dos dicen exactamente lo mismo.")
        sources = []
    else:
        task: Task = "comparison" if len(documents) == 2 else "summary"
        with (
            quota(supabase, membership.company_id, "readings", len(documents)),
            recorded(supabase, membership.company_id, task),
        ):
            sources = (_compare if task == "comparison" else _summarize)(ai, writer, *documents)
    for document in documents:
        if document.unread_images:
            images = (
                "1 imagen que no pude leer"
                if document.unread_images == 1
                else f"{document.unread_images} imágenes que no pude leer"
            )
            writer.add(
                f"\n\nAtención: {document.filename} tiene {images}. Puede faltar lo que digan."
            )
    by_page: dict[tuple, dict] = {}
    for source in sources:
        by_page.setdefault((source["document_id"], source["page_number"]), source)
    return ReadingAnswer(writer.text, list(by_page.values())[:MAX_SHOWN_SOURCES])


def _summarize(ai: GeminiAI, writer: _Writer, document: WholeDocument) -> list[dict]:
    sources = []
    for point in ai.summarize(document.fragments):
        # Sin saber de dónde salió no se puede comprobar: no se muestra.
        if not 1 <= point.fragment <= len(document.fragments):
            continue
        source = document.fragments[point.fragment - 1]
        page = page_label(document.filename, source["page_number"])
        writer.add(("\n" if sources else "") + f"- {point.text}" + (f" ({page})" if page else ""))
        sources.append(source)
    if not sources:
        writer.add("No encontré nada para resumir en ese documento.")
    return sources


def _compare(
    ai: GeminiAI, writer: _Writer, first: WholeDocument, second: WholeDocument
) -> list[dict]:
    """La IA explica las diferencias. Lo que ella saltea, igual se muestra."""
    missing = [first.missing_in(second), second.missing_in(first)]
    size = sum(passage.end - passage.start for side in missing for passage in side)
    if size > (len(first.text) + len(second.text)) / 2:
        missing = [[], []]  # No son dos versiones de lo mismo: casi todo sería una diferencia.
    texts = [[passage.text for passage in side] for side in missing]

    quoted: list[Passage] = []
    sources: list[dict] = []
    related, unproven = True, 0

    def quote(passages: Iterable[Passage]) -> None:
        for passage in passages:
            filename = passage.fragment["filename"]
            page = page_label(filename, passage.fragment["page_number"])
            writer.add(f"\n- {filename + (f', {page}' if page else '')}: «{passage.text}»")
            sources.append(passage.fragment)

    for part in ai.compare(first.pages, second.pages, *texts):
        if isinstance(part, Overview):
            related = part.related
            writer.add(part.overview)
        elif related:
            passages = _prove(part, first, second)
            if passages is None:
                unproven += 1
                continue
            title = {"changed": "Cambió", "added": "Se agregó", "removed": "Se sacó"}[part.kind]
            writer.add(f"\n\n{title}: {part.text}")
            quote(passages)
            quoted += passages
    if not related:
        return []

    skipped = [
        passage
        for side in missing
        for passage in side
        if not any(
            passage.fragment["document_id"] == other.fragment["document_id"]
            and passage.overlaps(other)
            for other in quoted
        )
    ]
    if skipped:
        writer.add("\n\nAdemás, esto está en uno solo de los dos:")
        quote(skipped[:MAX_LISTED])
        if len(skipped) > MAX_LISTED:
            writer.add(f"\n- Y {len(skipped) - MAX_LISTED} frases más.")
    elif unproven:
        which = "una diferencia" if unproven == 1 else f"{unproven} diferencias"
        writer.add(f"\n\nDejé afuera {which} porque no encontré la frase exacta en los documentos.")
    elif not quoted:
        writer.add("\n\nNo encontré diferencias en lo que dicen.")
    return sources


def _prove(change: Change, first: WholeDocument, second: WholeDocument) -> list[Passage] | None:
    """Dónde está cada cita. None si alguna no está, o si no es una diferencia."""
    before, after = (trim(quote) for quote in (change.first_quote, change.second_quote))
    in_first, in_second = first.find(before), second.find(after)
    if change.kind == "changed":
        if in_first and in_second and squash(before) != squash(after):
            return [in_first, in_second]
    elif change.kind == "added":
        if in_second and not first.find(after):
            return [in_second]
    elif in_first and not second.find(before):
        return [in_first]
    return None


def _check_whole(row: dict) -> WholeDocument:
    """Antes de gastar: lo que se le va a mandar a la IA es todo el texto guardado."""
    chunks = row["chunks"]
    received = len(chunks), sum(len(chunk["content"]) for chunk in chunks)
    document = WholeDocument(
        id=row["document_id"],
        filename=row["filename"],
        created_at=row["created_at"],
        unread_images=row["unread_images"] or 0,
        first_page=row["first_page"],
        last_page=row["last_page"],
        fragments=in_reading_order(chunks, {row["document_id"]: row["filename"]}),
    )
    # Al juntar los fragmentos se saca lo que se repite de uno a otro: cada uno tiene que seguir.
    text, position = document.text, 0
    for chunk in chunks:
        position = text.find(squash(without_head(chunk["content"])), max(position, 0))
        if position == -1:
            break
    if received != (row["chunk_count"], row["char_count"]) or position == -1:
        raise HTTPException(500, f"No se pudo leer completo {row['filename']}. Probá de nuevo.")
    return document


def _too_long(rows: list[dict]) -> TooLong:
    pages = 0
    for row in rows:
        if row["first_page"]:
            pages += min(row["last_page"], row["page_count"] or 1) - row["first_page"] + 1
        else:
            pages += row["page_count"] or ceil(row["char_count"] / CHARS_PER_PAGE)
    # Con las páginas de ese documento, que pueden tener más o menos texto que otras.
    readable = max(int(MAX_CHARS * pages / sum(row["char_count"] for row in rows)), 1)
    what = "Entre los dos tienen" if len(rows) == 2 else "Tiene"
    advice = (
        "Elegí un rango de páginas."
        if any(row["page_count"] for row in rows)
        else "Dividilo en archivos más chicos."
    )
    return TooLong(
        f"{what} unas {pages} páginas y puedo leer hasta {readable} por pedido. {advice}",
        LongReading(
            readable=readable,
            documents=[
                LongDocument(
                    document_id=row["document_id"],
                    filename=row["filename"],
                    pages=row["page_count"],
                )
                for row in rows
            ],
        ),
    )


def _request_text(documents: list[WholeDocument]) -> str:
    """Lo que queda como pregunta en el chat."""
    names = [
        document.filename
        + (
            f" (páginas {document.first_page} a {document.last_page})"
            if document.first_page
            else ""
        )
        for document in documents
    ]
    return f"Compará {names[0]} con {names[1]}" if len(names) == 2 else f"Resumí {names[0]}"
