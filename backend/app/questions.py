from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from supabase import Client, PostgrestAPIError

from app.ai import AIDep, AIError, GeminiAI
from app.auth import Membership, MembershipDep, SupabaseDep
from app.conversations import (
    HIDDEN,
    SOURCE_FOLDERS,
    Exchange,
    file_link,
    hidden_exchanges,
    require_conversation,
)
from app.db import FOREIGN_KEY_VIOLATION
from app.file_requests import create_file
from app.limits import SlowRequest
from app.usage import quota, refund

router = APIRouter(prefix="/companies/{company_id}/questions", tags=["preguntas"])

MATCH_COUNT = 8
HISTORY_COUNT = 6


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
    if body.conversation_id:
        require_conversation(supabase, membership, body.conversation_id)
    try:
        with quota(supabase, membership.company_id, "questions"):
            exchange = _answer(body, membership, supabase, ai)
    except AIError as error:
        raise HTTPException(503 if error.temporary else 502, str(error)) from error
    if exchange is None:
        # Cuenta como una pregunta más: la IA ya la había contestado.
        raise HTTPException(404, "Este chat se borró mientras se respondía la pregunta")
    return exchange


def _answer(
    body: Question, membership: Membership, supabase: Client, ai: GeminiAI
) -> dict | None:
    """None si el chat ya no existe."""
    question = body.question.replace("\x00", "")
    document_ids = body.document_ids and [str(id) for id in body.document_ids]
    history = (
        _recent_exchanges(supabase, membership, body.conversation_id)
        if body.conversation_id
        else []
    )
    file = None

    # "¿Y a quién?" no sirve para buscar: primero se completa con lo que se venía hablando.
    full_question = ai.complete_question(question, history) if history else question
    embedding = ai.embed_query(full_question)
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
        result = ai.answer(full_question, fragments)
        if result.file_format == "none":
            answer = result.answer
            # El modelo podría citar un número repetido o inexistente.
            numbers = dict.fromkeys(result.sources)
            sources = [fragments[n - 1] for n in numbers if 1 <= n <= len(fragments)]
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
            if file is None:
                refund(supabase, membership.company_id, "files")
    else:
        sources = []
        answer = (
            "Los documentos elegidos todavía no están listos o ya no están disponibles."
            if document_ids
            else "Todavía no hay documentos listos para consultar."
        )

    saved = (
        supabase.rpc(
            "save_exchange",
            {
                "p_company_id": membership.company_id,
                "p_user_id": membership.user_id,
                "p_conversation_id": body.conversation_id and str(body.conversation_id),
                "p_question": question,
                "p_answer": answer.replace("\x00", ""),
                "p_chunk_ids": [source["chunk_id"] for source in sources],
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
    # Armar un archivo puede tardar dos minutos: en ese tiempo pudo perder el acceso.
    stored = (
        supabase.table("conversation_exchanges")
        .select(SOURCE_FOLDERS)
        .eq("id", exchange_id)
        .execute()
        .data
    )
    if not stored:
        return None
    # Si falta una fuente es porque se borró su documento: ya no se sabe si lo podía ver.
    unknown = len(stored[0]["exchange_sources"]) < len(sources)
    if unknown or hidden_exchanges(supabase, membership, stored):
        return exchange | HIDDEN
    return exchange


def _recent_exchanges(
    supabase: Client, membership: Membership, conversation_id: UUID
) -> list[dict]:
    rows = (
        supabase.table("conversation_exchanges")
        .select(f"question, answer, exchange_files(name), {SOURCE_FOLDERS}")
        .eq("conversation_id", str(conversation_id))
        .order("id", desc=True)
        .limit(HISTORY_COUNT)
        .execute()
        .data
    )
    # La IA podría repetir en otra respuesta lo que esa persona ya no puede ver.
    hidden = hidden_exchanges(supabase, membership, rows)
    return [
        {
            "question": row["question"],
            "answer": row["answer"],
            "file": row["exchange_files"] and row["exchange_files"]["name"],
        }
        for row in reversed(rows)
        if row["id"] not in hidden
    ]
