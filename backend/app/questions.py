from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints
from supabase import Client

from app.ai import AIDep, AIError
from app.auth import MembershipDep, SupabaseDep
from app.conversations import Exchange, file_link, require_conversation
from app.file_requests import create_file

router = APIRouter(prefix="/companies/{company_id}/questions", tags=["preguntas"])

MATCH_COUNT = 8
HISTORY_COUNT = 6


class Question(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    conversation_id: UUID | None = None  # Sin este dato, empieza un chat nuevo.


class SavedExchange(Exchange):
    conversation_id: UUID


@router.post("", response_model=SavedExchange)
def ask_question(
    body: Question, membership: MembershipDep, supabase: SupabaseDep, ai: AIDep
) -> dict:
    question = body.question.replace("\x00", "")
    history = []
    file = None
    if body.conversation_id:
        require_conversation(supabase, membership, body.conversation_id)
        history = _recent_exchanges(supabase, body.conversation_id)

    try:
        # "¿Y a quién?" no sirve para buscar: primero se completa con lo que se venía hablando.
        full_question = ai.complete_question(question, history) if history else question
        embedding = ai.embed_query(full_question)
        fragments = (
            supabase.rpc(
                "match_document_chunks",
                {
                    "p_company_id": membership.company_id,
                    "p_query_embedding": embedding,
                    "p_match_count": MATCH_COUNT,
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
                created = create_file(
                    supabase,
                    ai,
                    membership.company_id,
                    full_question,
                    embedding,
                    result.file_format,
                )
                answer, sources, file = created.answer, created.sources, created.file
        else:
            answer, sources = "Todavía no hay documentos listos para consultar.", []
    except AIError as error:
        raise HTTPException(503 if error.temporary else 502, str(error)) from error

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
        raise HTTPException(404, "Este chat se borró mientras se respondía la pregunta")
    exchange_id, conversation_id = saved[0]["exchange_id"], saved[0]["conversation_id"]
    if file:
        supabase.table("exchange_files").insert(
            {
                "exchange_id": exchange_id,
                "name": file.filename,
                "content": file.model_dump(mode="json"),
            }
        ).execute()
    return {
        "id": exchange_id,
        "conversation_id": conversation_id,
        "question": question,
        "answer": answer,
        "sources": sources,
        "file": file
        and file_link(membership, conversation_id, exchange_id, file.filename),
    }


def _recent_exchanges(supabase: Client, conversation_id: UUID) -> list[dict]:
    rows = (
        supabase.table("conversation_exchanges")
        .select("question, answer, exchange_files(name)")
        .eq("conversation_id", str(conversation_id))
        .order("id", desc=True)
        .limit(HISTORY_COUNT)
        .execute()
        .data
    )
    return [
        {
            "question": row["question"],
            "answer": row["answer"],
            "file": row["exchange_files"] and row["exchange_files"]["name"],
        }
        for row in reversed(rows)
    ]
