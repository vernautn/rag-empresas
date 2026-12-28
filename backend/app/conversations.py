from dataclasses import dataclass
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Response
from pydantic import BaseModel, StringConstraints
from supabase import Client, PostgrestAPIError

from app.auth import Membership, MembershipDep, SupabaseDep, open_to_visitors
from app.company_brand import load_brand
from app.db import FOREIGN_KEY_VIOLATION
from app.documents import current_documents
from app.files import (
    DOWNLOADS,
    MEDIA_TYPES,
    ExcelPreview,
    FileFormat,
    GeneratedFile,
    WordPreview,
)
from app.limits import SlowRequest
from app.pdf import render_file

router = APIRouter(prefix="/companies/{company_id}/conversations", tags=["chats"])

MAX_LISTED = 100

ExchangeId = Annotated[int, Path(ge=1, lt=2**63)]
ShortText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]+$"
    ),
]


class Source(BaseModel):
    document_id: UUID
    filename: str
    page_number: int | None
    content: str


class Conversation(BaseModel):
    id: UUID
    title: str
    document_ids: list[UUID] | None  # Los elegidos para este chat. Null: todos.


class FoundConversation(Conversation):
    excerpt: str | None  # El pedazo donde está lo que se buscó. Nulo si está en el nombre.


class Search(BaseModel):
    text: ShortText


class Rename(BaseModel):
    title: ShortText


class FileLink(BaseModel):
    name: str
    path: str
    formats: list[FileFormat]  # El primero es el que se pidió.


class Exchange(BaseModel):
    id: int
    question: str
    answer: str
    sources: list[Source]
    file: FileLink | None
    hidden: bool = False  # Usó documentos que esa persona ya no ve: va solo la pregunta.
    outdated: list[str] = []  # Los documentos que usó y después se reemplazaron.


class OfferedDocument(BaseModel):
    document_id: UUID
    filename: str


class Offer(BaseModel):
    """Los documentos que pueden ser, cuando se pide resumir o comparar sin decir cuáles."""

    task: Literal["summary", "comparison"]
    documents: list[OfferedDocument]


class SavedExchange(Exchange):
    conversation_id: UUID
    offer: Offer | None = None  # Solo al responder: no se guarda.


HIDDEN = {"answer": "", "sources": [], "file": None, "hidden": True, "outdated": []}


@router.get("", response_model=list[Conversation])
def list_conversations(membership: MembershipDep, supabase: SupabaseDep) -> list[dict]:
    return (
        supabase.table("conversations")
        .select("id, title, document_ids")
        .eq("company_id", membership.company_id)
        .eq("user_id", membership.user_id)
        .order("updated_at", desc=True)
        .limit(MAX_LISTED)
        .execute()
        .data
    )


@router.post("/search", response_model=list[FoundConversation])
@open_to_visitors
def search_conversations(
    body: Search, membership: MembershipDep, supabase: SupabaseDep
) -> list[dict]:
    """En todos los chats propios, no solo en los que se listan.

    Es un POST para que lo que se busca no quede en la dirección, que se anota en el registro.
    """
    owner = {"p_company_id": membership.company_id, "p_user_id": membership.user_id}
    return supabase.rpc("search_conversations", owner | {"p_text": body.text}).execute().data


@router.patch("/{conversation_id}", status_code=204)
@open_to_visitors
def rename_conversation(
    conversation_id: UUID, body: Rename, membership: MembershipDep, supabase: SupabaseDep
) -> None:
    require_conversation(supabase, membership, conversation_id)
    # Sin tocar `updated_at`: la lista no cambia de orden.
    supabase.table("conversations").update({"title": body.title}).eq(
        "id", str(conversation_id)
    ).execute()


@router.get("/{conversation_id}", response_model=list[Exchange])
def get_exchanges(
    conversation_id: UUID, membership: MembershipDep, supabase: SupabaseDep
) -> list[dict]:
    require_conversation(supabase, membership, conversation_id)
    rows = (
        supabase.table("conversation_exchanges")
        .select(
            "id, question, answer, exchange_sources(position, "
            "document_chunks(document_id, page_number, content, documents(filename))), "
            "exchange_files(name)"
        )
        .eq("conversation_id", str(conversation_id))
        .order("id")
        .execute()
        .data
    )
    states = exchange_states(supabase, membership, [row["id"] for row in rows])
    return [
        row | HIDDEN
        if states[row["id"]].hidden
        else row
        | {
            "sources": [
                source["document_chunks"]
                | {"filename": source["document_chunks"]["documents"]["filename"]}
                for source in sorted(row["exchange_sources"], key=lambda s: s["position"])
            ],
            "file": row["exchange_files"]
            and file_link(
                membership, conversation_id, row["id"], row["exchange_files"]["name"]
            ),
            "outdated": states[row["id"]].outdated,
        }
        for row in rows
        if row["id"] in states  # Si no, se borró recién.
    ]


@router.get(
    "/{conversation_id}/files/{exchange_id}",
    response_class=Response,
    dependencies=[SlowRequest],
)
def download_file(
    conversation_id: UUID,
    exchange_id: ExchangeId,
    membership: MembershipDep,
    supabase: SupabaseDep,
    format: FileFormat | None = None,
) -> Response:
    name, file = _find_file(supabase, membership, conversation_id, exchange_id)
    chosen = format or file.extension
    if chosen not in DOWNLOADS[file.extension]:
        raise HTTPException(422, "Este archivo no se puede descargar en ese formato")
    name = f"{name.rpartition('.')[0]}.{chosen}"
    return Response(
        render_file(file, chosen, load_brand(supabase, membership.company_id)),
        media_type=MEDIA_TYPES[chosen],
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@router.get(
    "/{conversation_id}/files/{exchange_id}/preview",
    response_model=ExcelPreview | WordPreview,
)
def preview_file(
    conversation_id: UUID,
    exchange_id: ExchangeId,
    membership: MembershipDep,
    supabase: SupabaseDep,
) -> ExcelPreview | WordPreview:
    return _find_file(supabase, membership, conversation_id, exchange_id)[1].preview()


def _find_file(
    supabase: Client, membership: Membership, conversation_id: UUID, exchange_id: int
) -> tuple[str, GeneratedFile]:
    require_conversation(supabase, membership, conversation_id)
    rows = (
        supabase.table("exchange_files")
        .select("name, content, conversation_exchanges!inner(conversation_id)")
        .eq("exchange_id", exchange_id)
        .eq("conversation_exchanges.conversation_id", str(conversation_id))
        .execute()
        .data
    )
    state = exchange_states(supabase, membership, [exchange_id]).get(exchange_id)
    if not rows or state is None or state.hidden:
        raise HTTPException(404, "Archivo no encontrado")
    return rows[0]["name"], GeneratedFile.model_validate(rows[0]["content"])


@router.delete("/{conversation_id}", status_code=204)
@open_to_visitors
def delete_conversation(
    conversation_id: UUID, membership: MembershipDep, supabase: SupabaseDep
) -> None:
    require_conversation(supabase, membership, conversation_id)
    supabase.table("conversations").delete().eq("id", str(conversation_id)).execute()


@dataclass(frozen=True)
class ExchangeState:
    hidden: bool  # Usó algo que está en una carpeta que esa persona no ve.
    outdated: list[str]


def exchange_states(
    supabase: Client, membership: Membership, exchange_ids: list[int]
) -> dict[int, ExchangeState]:
    """Se pregunta cada vez y no se borra nada: si recupera el acceso, las vuelve a ver.

    Los que no están en un chat de esa persona, o ya no existen, no vienen.
    """
    owner = {"p_company_id": membership.company_id, "p_user_id": membership.user_id}
    rows = (
        supabase.rpc("exchange_state", owner | {"p_exchange_ids": exchange_ids}).execute().data
    )
    return {row["exchange_id"]: ExchangeState(row["hidden"], row["outdated"]) for row in rows}


def file_link(
    membership: Membership, conversation_id: UUID | str, exchange_id: int, name: str
) -> dict:
    path = f"/companies/{membership.company_id}/conversations/{conversation_id}"
    return {
        "name": name,
        "path": f"{path}/files/{exchange_id}",
        "formats": DOWNLOADS[name.rpartition(".")[2]],
    }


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


def save_exchange(
    supabase: Client,
    membership: Membership,
    conversation_id: UUID | None,
    question: str,
    answer: str,
    sources: list[dict],
    used: set[str],
    document_ids: list[str] | None,
    file: GeneratedFile | None = None,
    offer: Offer | None = None,
) -> dict | None:
    """Guarda lo que se respondió y lo devuelve como se muestra. None si el chat ya no existe.

    `used` son todos los documentos de donde salió, y `document_ids`, los elegidos para el chat.
    """
    answer = answer.replace("\x00", "")
    saved = (
        supabase.rpc(
            "save_exchange",
            {
                "p_company_id": membership.company_id,
                "p_user_id": membership.user_id,
                "p_conversation_id": conversation_id and str(conversation_id),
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
    exchange_id, new_id = saved[0]["exchange_id"], saved[0]["conversation_id"]
    if document_ids or conversation_id:
        # Al volver a abrir el chat, sigue con los mismos documentos.
        document_ids = current_documents(supabase, membership, document_ids)
        supabase.table("conversations").update({"document_ids": document_ids}).eq(
            "id", new_id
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
        "conversation_id": new_id,
        "question": question,
        "answer": answer,
        "sources": sources,
        "file": file and file_link(membership, new_id, exchange_id, file.filename),
        "offer": offer,
    }
    # Armar un archivo o leer un documento entero puede tardar dos minutos: en ese tiempo pudo
    # perder el acceso, o pudieron reemplazar algo de lo que usó.
    state = exchange_states(supabase, membership, [exchange_id]).get(exchange_id)
    if state is None:
        return None
    return exchange | (HIDDEN if state.hidden else {"outdated": state.outdated})
