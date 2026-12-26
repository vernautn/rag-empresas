from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Response
from pydantic import BaseModel
from supabase import Client

from app.auth import Membership, MembershipDep, SupabaseDep
from app.files import (
    DOWNLOADS,
    MEDIA_TYPES,
    ExcelPreview,
    FileFormat,
    GeneratedFile,
    WordPreview,
)
from app.folders import visible_folders
from app.limits import SlowRequest
from app.pdf import render_pdf

router = APIRouter(prefix="/companies/{company_id}/conversations", tags=["chats"])

MAX_LISTED = 100

ExchangeId = Annotated[int, Path(ge=1, lt=2**63)]


class Source(BaseModel):
    document_id: UUID
    filename: str
    page_number: int | None
    content: str


class Conversation(BaseModel):
    id: UUID
    title: str
    document_ids: list[UUID] | None  # Los elegidos para este chat. Null: todos.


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


HIDDEN = {"answer": "", "sources": [], "file": None, "hidden": True}

# Lo que `hidden_exchanges` necesita de cada intercambio.
SOURCE_FOLDERS = "id, exchange_sources(document_chunks(documents(folder_id)))"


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


@router.get("/{conversation_id}", response_model=list[Exchange])
def get_exchanges(
    conversation_id: UUID, membership: MembershipDep, supabase: SupabaseDep
) -> list[dict]:
    require_conversation(supabase, membership, conversation_id)
    rows = (
        supabase.table("conversation_exchanges")
        .select(
            "id, question, answer, exchange_sources(position, "
            "document_chunks(document_id, page_number, content, documents(filename, folder_id))), "
            "exchange_files(name)"
        )
        .eq("conversation_id", str(conversation_id))
        .order("id")
        .execute()
        .data
    )
    hidden = hidden_exchanges(supabase, membership, rows)
    return [
        row | HIDDEN
        if row["id"] in hidden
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
        }
        for row in rows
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
    pdf = chosen == "pdf"
    name = f"{name.rpartition('.')[0]}.{chosen}"
    return Response(
        render_pdf(file.content.title, file.preview()) if pdf else file.render(),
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
        .select(f"name, content, conversation_exchanges!inner(conversation_id, {SOURCE_FOLDERS})")
        .eq("exchange_id", exchange_id)
        .eq("conversation_exchanges.conversation_id", str(conversation_id))
        .execute()
        .data
    )
    exchanges = [row["conversation_exchanges"] for row in rows]
    if not rows or hidden_exchanges(supabase, membership, exchanges):
        raise HTTPException(404, "Archivo no encontrado")
    return rows[0]["name"], GeneratedFile.model_validate(rows[0]["content"])


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: UUID, membership: MembershipDep, supabase: SupabaseDep
) -> None:
    require_conversation(supabase, membership, conversation_id)
    supabase.table("conversations").delete().eq("id", str(conversation_id)).execute()


def hidden_exchanges(
    supabase: Client, membership: Membership, exchanges: list[dict]
) -> set[int]:
    """Los que no se le muestran, porque alguna fuente está en una carpeta que esa persona no ve.

    Se pregunta cada vez y no se borra nada: si recupera el acceso, vuelven a aparecer.
    """
    visible = {None, *(folder["id"] for folder in visible_folders(supabase, membership))}
    return {
        exchange["id"]
        for exchange in exchanges
        for source in exchange["exchange_sources"]
        if source["document_chunks"]["documents"]["folder_id"] not in visible
    }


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
