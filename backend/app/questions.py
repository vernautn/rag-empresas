from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints

from app.ai import AIDep, AIError
from app.auth import MembershipDep, SupabaseDep

router = APIRouter(prefix="/companies/{company_id}/questions", tags=["preguntas"])

MATCH_COUNT = 8


class Question(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


class Source(BaseModel):
    document_id: UUID
    filename: str
    page_number: int | None
    content: str


class AnswerWithSources(BaseModel):
    answer: str
    sources: list[Source]


@router.post("", response_model=AnswerWithSources)
def ask_question(
    body: Question, membership: MembershipDep, supabase: SupabaseDep, ai: AIDep
) -> dict:
    try:
        fragments = (
            supabase.rpc(
                "match_document_chunks",
                {
                    "p_company_id": membership.company_id,
                    "p_query_embedding": ai.embed_query(body.question),
                    "p_match_count": MATCH_COUNT,
                },
            )
            .execute()
            .data
        )
        if not fragments:
            return {
                "answer": "Todavía no hay documentos listos para consultar.",
                "sources": [],
            }
        result = ai.answer(body.question, fragments)
    except AIError as error:
        raise HTTPException(503 if error.temporary else 502, str(error)) from error

    # El modelo podría citar un número repetido o inexistente.
    numbers = [n for n in dict.fromkeys(result.sources) if 1 <= n <= len(fragments)]
    return {"answer": result.answer, "sources": [fragments[n - 1] for n in numbers]}
