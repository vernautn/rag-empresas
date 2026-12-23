from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from supabase import Client

from app.auth import Membership, MembershipDep, SupabaseDep

router = APIRouter(prefix="/companies/{company_id}/conversations", tags=["chats"])

MAX_LISTED = 100


class Source(BaseModel):
    document_id: UUID
    filename: str
    page_number: int | None
    content: str


class Conversation(BaseModel):
    id: UUID
    title: str


class Exchange(BaseModel):
    id: int
    question: str
    answer: str
    sources: list[Source]


@router.get("", response_model=list[Conversation])
def list_conversations(membership: MembershipDep, supabase: SupabaseDep) -> list[dict]:
    return (
        supabase.table("conversations")
        .select("id, title")
        .eq("company_id", membership.company_id)
        .eq("user_id", membership.user_id)
        .order("updated_at", desc=True)
        .limit(MAX_LISTED)
        .execute()
        .data
    )


@router.get("/{conversation_id}", response_model=list[Exchange])
def get_exchanges(
    conversation_id: UUID, membership: MembershipDep, supabase: SupabaseDep
) -> list[dict]:
    require_conversation(supabase, membership, conversation_id)
    rows = (
        supabase.table("conversation_exchanges")
        .select(
            "id, question, answer, exchange_sources(position, "
            "document_chunks(document_id, page_number, content, documents(filename)))"
        )
        .eq("conversation_id", str(conversation_id))
        .order("id")
        .execute()
        .data
    )
    return [
        row
        | {
            "sources": [
                source["document_chunks"]
                | {"filename": source["document_chunks"]["documents"]["filename"]}
                for source in sorted(row["exchange_sources"], key=lambda s: s["position"])
            ]
        }
        for row in rows
    ]


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: UUID, membership: MembershipDep, supabase: SupabaseDep
) -> None:
    require_conversation(supabase, membership, conversation_id)
    supabase.table("conversations").delete().eq("id", str(conversation_id)).execute()


def require_conversation(
    supabase: Client, membership: Membership, conversation_id: UUID
) -> None:
    """Un chat ajeno responde igual que uno que no existe."""
    found = (
        supabase.table("conversations")
        .select("id")
        .eq("id", str(conversation_id))
        .eq("company_id", membership.company_id)
        .eq("user_id", membership.user_id)
        .execute()
        .data
    )
    if not found:
        raise HTTPException(404, "Chat no encontrado")
