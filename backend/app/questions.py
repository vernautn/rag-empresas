import re
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from supabase import Client

from app.ai import AIDep, AIError, GeminiAI
from app.auth import Membership, MembershipDep, SupabaseDep, open_to_visitors
from app.conversations import (
    Offer,
    SavedExchange,
    exchange_states,
    require_conversation,
    save_exchange,
)
from app.documents import current_documents
from app.file_requests import create_file
from app.limits import DemoQuestion, SlowRequest
from app.readings import Choice, Task, TooLong, answer_reading, read_documents
from app.streaming import OnText, stream
from app.usage import quota, recorded, refund

router = APIRouter(prefix="/companies/{company_id}/questions", tags=["preguntas"])

MATCH_COUNT = 8
HISTORY_COUNT = 6
MAX_OFFERED = 6
# En lugar de la respuesta que usó una versión anterior: así "¿y ahora?" se entiende, pero la IA no
# repite un dato viejo.
OUTDATED = "(Esta respuesta ya no vale: usó un documento que después se reemplazó.)"


class Question(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    conversation_id: UUID | None = None  # Sin este dato, empieza un chat nuevo.
    # Para responder solo con esos documentos.
    document_ids: Annotated[list[UUID], Field(min_length=1, max_length=1000)] | None = None


@router.post("", response_model=SavedExchange, dependencies=[DemoQuestion, SlowRequest])
@open_to_visitors
def ask_question(
    body: Question, membership: MembershipDep, supabase: SupabaseDep, ai: AIDep
) -> dict:
    return _ask(body, membership, supabase, ai)


@router.post("/stream", dependencies=[DemoQuestion])
@open_to_visitors
async def stream_question(
    body: Question, membership: MembershipDep, supabase: SupabaseDep, ai: AIDep
) -> StreamingResponse:
    """Lo mismo, pero el texto llega a medida que la IA lo escribe. Ver `app.streaming`."""
    return await stream(
        membership.user_id,
        lambda on_text: SavedExchange.model_validate(
            _ask(body, membership, supabase, ai, on_text)
        ),
    )


def _ask(
    body: Question,
    membership: Membership,
    supabase: Client,
    ai: GeminiAI,
    on_text: OnText | None = None,
) -> dict:
    if body.conversation_id:
        require_conversation(supabase, membership, body.conversation_id)
    try:
        with (
            quota(supabase, membership.company_id, "questions"),
            recorded(supabase, membership.company_id, "question"),
        ):
            exchange = _answer(body, membership, supabase, ai, on_text)
    except AIError as error:
        raise HTTPException(503 if error.temporary else 502, str(error)) from error
    if exchange is None:
        # Cuenta como una pregunta más: la IA ya la había contestado.
        raise HTTPException(404, "Este chat se borró mientras se respondía la pregunta")
    return exchange


def _answer(
    body: Question,
    membership: Membership,
    supabase: Client,
    ai: GeminiAI,
    on_text: OnText | None,
) -> dict | None:
    """None si el chat ya no existe."""
    question = body.question.replace("\x00", "")
    document_ids = body.document_ids and [str(id) for id in body.document_ids]
    history, used = (
        _recent_exchanges(supabase, membership, body.conversation_id)
        if body.conversation_id
        else ([], set())
    )
    file = offer = None

    # "¿Y a quién?" no sirve para buscar: primero se completa con lo que se venía hablando.
    full_question = ai.complete_question(question, history) if history else question
    # Lo que ya se habló llega a la respuesta solo por ahí: si se entendía sola, no trajo nada.
    if _words(full_question) == _words(question):
        used = set()
    embedding = ai.embed_query(full_question)
    document_ids = current_documents(supabase, membership, document_ids)
    fragments = (
        supabase.rpc(
            "search_chunks",
            {
                "p_company_id": membership.company_id,
                "p_user_id": membership.user_id,
                "p_query_embedding": embedding,
                "p_match_count": MATCH_COUNT,
                "p_document_ids": document_ids,
            },
        )
        .execute()
        .data
    )
    if fragments:
        result = ai.answer(full_question, fragments, on_text)
        if result.wants in ("summary", "comparison"):
            read = _read_whole(
                supabase, ai, membership, embedding, result.wants, document_ids, on_text
            )
            answer, sources, offer = read.answer, read.sources, read.offer
            used |= read.document_ids
        elif result.wants == "answer":
            answer = result.answer
            # El modelo podría citar un número repetido o inexistente.
            numbers = dict.fromkeys(result.sources)
            sources = [fragments[n - 1] for n in numbers if 1 <= n <= len(fragments)]
            used |= {source["document_id"] for source in sources}
        else:
            with (
                quota(supabase, membership.company_id, "files"),
                recorded(supabase, membership.company_id, "file"),
            ):
                created = create_file(
                    supabase,
                    ai,
                    membership,
                    full_question,
                    embedding,
                    result.wants,
                    document_ids,
                )
            answer, sources, file = created.answer, created.sources, created.file
            used |= created.document_ids
            if file is None:
                refund(supabase, membership.company_id, "files")
    else:
        sources = []
        answer = (
            "Los documentos elegidos todavía no están listos o ya no están disponibles."
            if document_ids
            else "Todavía no hay documentos listos para consultar."
        )

    return save_exchange(
        supabase,
        membership,
        body.conversation_id,
        question,
        answer,
        sources,
        used,
        document_ids,
        file,
        offer,
    )


@dataclass(frozen=True)
class WholeReading:
    answer: str
    sources: list[dict]
    document_ids: set[str]
    offer: Offer | None = None


def _read_whole(
    supabase: Client,
    ai: GeminiAI,
    membership: Membership,
    embedding: list[float],
    task: Task,
    document_ids: list[str] | None,
    on_text: OnText | None,
) -> WholeReading:
    """Resume o compara si ya se sabe con qué documentos. Si no, ofrece los que pueden ser."""
    needed = 2 if task == "comparison" else 1
    search = {
        "p_company_id": membership.company_id,
        "p_user_id": membership.user_id,
        "p_query_embedding": embedding,
        "p_document_ids": document_ids,
    }
    found = supabase.rpc("rank_visible_documents", search).execute().data
    if len(found) < needed:
        return WholeReading(
            "Para comparar hacen falta dos documentos. Elegilos acá abajo.", [], set()
        )
    if len(found) > needed:
        offer = Offer(task=task, documents=found[:MAX_OFFERED])
        question = (
            "¿Cuáles querés que compare? Elegí dos acá abajo."
            if task == "comparison"
            else "¿Cuál querés que resuma? Elegilo acá abajo."
        )
        return WholeReading(question, [], set(), offer)
    choices = [Choice(document_id=document["document_id"]) for document in found]
    ids = {document["document_id"] for document in found}
    try:
        documents = read_documents(supabase, membership, choices)
    except TooLong as error:
        return WholeReading(str(error.detail), [], ids)
    result = answer_reading(supabase, ai, membership, documents, on_text)
    return WholeReading(result.answer, result.sources, ids)


def _recent_exchanges(
    supabase: Client, membership: Membership, conversation_id: UUID
) -> tuple[list[dict], set[str]]:
    """Lo último que se habló, y los documentos de donde salió."""
    rows = (
        supabase.table("conversation_exchanges")
        .select("id, question, answer, exchange_files(name), exchange_documents(document_id)")
        .eq("conversation_id", str(conversation_id))
        .order("id", desc=True)
        .limit(HISTORY_COUNT)
        .execute()
        .data
    )
    states = exchange_states(supabase, membership, [row["id"] for row in rows])
    history, used = [], set()
    for row in reversed(rows):
        state = states.get(row["id"])
        # La IA podría repetir en otra respuesta lo que esa persona ya no puede ver.
        if state is None or state.hidden:
            continue
        answer, file = OUTDATED, None
        if not state.outdated:
            answer, file = row["answer"], row["exchange_files"] and row["exchange_files"]["name"]
            used |= {document["document_id"] for document in row["exchange_documents"]}
        history.append({"question": row["question"], "answer": answer, "file": file})
    return history, used


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())
