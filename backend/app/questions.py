import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Callable
from functools import partial
from typing import Annotated
from uuid import UUID

from anyio import CapacityLimiter, to_thread
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints
from supabase import Client, PostgrestAPIError

from app.ai import AIDep, AIError, GeminiAI
from app.auth import Membership, MembershipDep, SupabaseDep
from app.conversations import (
    HIDDEN,
    Exchange,
    exchange_states,
    file_link,
    require_conversation,
)
from app.db import FOREIGN_KEY_VIOLATION
from app.documents import current_documents
from app.file_requests import create_file
from app.limits import MAX_SLOW_REQUESTS_IN_TOTAL, SlowRequest, slow_request
from app.usage import quota, refund

router = APIRouter(prefix="/companies/{company_id}/questions", tags=["preguntas"])

logger = logging.getLogger(__name__)

MATCH_COUNT = 8
HISTORY_COUNT = 6
# En lugar de la respuesta que usó una versión anterior: así "¿y ahora?" se entiende, pero la IA no
# repite un dato viejo.
OUTDATED = "(Esta respuesta ya no vale: usó un documento que después se reemplazó.)"

# Aparte de los hilos del servidor: así lo demás no espera a que la IA termine de escribir.
_streaming = CapacityLimiter(MAX_SLOW_REQUESTS_IN_TOTAL)
_unfinished: set[asyncio.Task] = set()  # Python puede descartar a mitad una que nadie guarda.


class Question(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    conversation_id: UUID | None = None  # Sin este dato, empieza un chat nuevo.
    # Para responder solo con esos documentos.
    document_ids: Annotated[list[UUID], Field(min_length=1, max_length=1000)] | None = None


class SavedExchange(Exchange):
    conversation_id: UUID


@router.post("", response_model=SavedExchange, dependencies=[SlowRequest])
def ask_question(
    body: Question, membership: MembershipDep, supabase: SupabaseDep, ai: AIDep
) -> dict:
    return _ask(body, membership, supabase, ai)


@router.post("/stream")
async def stream_question(
    body: Question, membership: MembershipDep, supabase: SupabaseDep, ai: AIDep
) -> StreamingResponse:
    """Lo mismo, pero el texto llega a medida que la IA lo escribe.

    Cada renglón es un JSON: `{"text": …}` por cada pedazo y, al final, `{"exchange": …}` con lo que
    se guardó o `{"error": …}`. Lo que falla antes del primer pedazo responde con su código, como en
    cualquier ruta. Si se corta la conexión, igual se termina y se guarda: la IA ya está trabajando,
    y si no contara, cortando a tiempo se la podría usar sin límite.
    """
    events: asyncio.Queue[dict | HTTPException] = asyncio.Queue()
    send = partial(asyncio.get_running_loop().call_soon_threadsafe, events.put_nowait)

    def work() -> dict:
        return _ask(body, membership, supabase, ai, lambda text: send({"text": text}))

    async def run() -> None:
        try:
            # Hasta que termina de verdad, y no hasta que se corta la conexión.
            with slow_request(membership.user_id):
                exchange = await to_thread.run_sync(work, limiter=_streaming)
            saved = SavedExchange.model_validate(exchange).model_dump(mode="json")
            events.put_nowait({"exchange": saved})
        except HTTPException as error:
            events.put_nowait(error)
        except Exception:
            logger.exception("Falló una pregunta")
            events.put_nowait(HTTPException(500, "Algo falló al responder. Probá de nuevo."))

    task = asyncio.create_task(run())
    _unfinished.add(task)
    task.add_done_callback(_unfinished.discard)

    first = await events.get()
    if isinstance(first, HTTPException):
        raise first

    async def lines() -> AsyncIterator[str]:
        event = first
        while "text" in event:
            yield json.dumps(event, ensure_ascii=False) + "\n"
            event = await events.get()
            if isinstance(event, HTTPException):
                event = {"error": event.detail}
        yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


def _ask(
    body: Question,
    membership: Membership,
    supabase: Client,
    ai: GeminiAI,
    on_text: Callable[[str], None] | None = None,
) -> dict:
    if body.conversation_id:
        require_conversation(supabase, membership, body.conversation_id)
    try:
        with quota(supabase, membership.company_id, "questions"):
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
    on_text: Callable[[str], None] | None,
) -> dict | None:
    """None si el chat ya no existe."""
    question = body.question.replace("\x00", "")
    document_ids = body.document_ids and [str(id) for id in body.document_ids]
    history, used = (
        _recent_exchanges(supabase, membership, body.conversation_id)
        if body.conversation_id
        else ([], set())
    )
    file = None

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
        if result.file_format == "none":
            answer = result.answer
            # El modelo podría citar un número repetido o inexistente.
            numbers = dict.fromkeys(result.sources)
            sources = [fragments[n - 1] for n in numbers if 1 <= n <= len(fragments)]
            used |= {source["document_id"] for source in sources}
        else:
            with quota(supabase, membership.company_id, "files"):
                created = create_file(
                    supabase,
                    ai,
                    membership,
                    full_question,
                    embedding,
                    result.file_format,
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

    answer = answer.replace("\x00", "")
    saved = (
        supabase.rpc(
            "save_exchange",
            {
                "p_company_id": membership.company_id,
                "p_user_id": membership.user_id,
                "p_conversation_id": body.conversation_id and str(body.conversation_id),
                "p_question": question,
                "p_answer": answer,
                "p_chunk_ids": [source["chunk_id"] for source in sources],
                "p_document_ids": sorted(used),
            },
        )
        .execute()
        .data
    )
    if not saved:
        return None
    exchange_id, conversation_id = saved[0]["exchange_id"], saved[0]["conversation_id"]
    if document_ids or body.conversation_id:
        # Al volver a abrir el chat, sigue con los mismos documentos.
        document_ids = current_documents(supabase, membership, document_ids)
        supabase.table("conversations").update({"document_ids": document_ids}).eq(
            "id", conversation_id
        ).execute()
    if file:
        try:
            supabase.table("exchange_files").insert(
                {
                    "exchange_id": exchange_id,
                    "name": file.filename,
                    "content": file.model_dump(mode="json"),
                }
            ).execute()
        except PostgrestAPIError as error:
            if error.code == FOREIGN_KEY_VIOLATION:  # Se borró el chat, y con él la respuesta.
                return None
            raise
    exchange = {
        "id": exchange_id,
        "conversation_id": conversation_id,
        "question": question,
        "answer": answer,
        "sources": sources,
        "file": file
        and file_link(membership, conversation_id, exchange_id, file.filename),
    }
    # Armar un archivo puede tardar dos minutos: en ese tiempo pudo perder el acceso, o pudieron
    # reemplazar algo de lo que usó.
    state = exchange_states(supabase, membership, [exchange_id]).get(exchange_id)
    if state is None:
        return None
    return exchange | (HIDDEN if state.hidden else {"outdated": state.outdated})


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
