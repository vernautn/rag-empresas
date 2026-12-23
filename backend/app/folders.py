"""Carpetas de documentos. Las restringidas solo las ven los administradores y quienes ellos elijan."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from supabase import Client, PostgrestAPIError

from app.auth import AdminDep, Membership, MembershipDep, SupabaseDep

router = APIRouter(prefix="/companies/{company_id}/folders", tags=["carpetas"])

UNIQUE_VIOLATION = "23505"
FOREIGN_KEY_VIOLATION = "23503"


class FolderData(BaseModel):
    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00]*$"
        ),
    ]
    restricted: bool
    user_ids: Annotated[list[UUID], Field(max_length=1000)] = []


class Folder(BaseModel):
    id: UUID
    name: str
    restricted: bool
    user_ids: list[UUID]  # Quiénes la ven, además de los administradores. Solo para ellos.


@router.get("", response_model=list[Folder])
def list_folders(membership: MembershipDep, supabase: SupabaseDep) -> list[dict]:
    return visible_folders(supabase, membership)


@router.post("", status_code=201, response_model=Folder)
def create_folder(body: FolderData, admin: AdminDep, supabase: SupabaseDep) -> dict:
    return _save(supabase, admin, None, body)


@router.put("/{folder_id}", response_model=Folder)
def update_folder(
    folder_id: UUID, body: FolderData, admin: AdminDep, supabase: SupabaseDep
) -> dict:
    return _save(supabase, admin, folder_id, body)


@router.delete("/{folder_id}", status_code=204)
def delete_folder(folder_id: UUID, admin: AdminDep, supabase: SupabaseDep) -> None:
    try:
        supabase.table("folders").delete().eq("id", str(folder_id)).eq(
            "company_id", admin.company_id
        ).execute()
    except PostgrestAPIError as error:
        if error.code == FOREIGN_KEY_VIOLATION:
            raise HTTPException(
                409, "La carpeta tiene documentos. Movelos o borralos primero."
            ) from error
        raise


def visible_folders(supabase: Client, membership: Membership) -> list[dict]:
    return (
        supabase.rpc(
            "visible_folders",
            {"p_company_id": membership.company_id, "p_user_id": membership.user_id},
        )
        .execute()
        .data
    )


def _save(
    supabase: Client, admin: Membership, folder_id: UUID | None, body: FolderData
) -> dict:
    try:
        saved_id = (
            supabase.rpc(
                "save_folder",
                {
                    "p_company_id": admin.company_id,
                    "p_folder_id": folder_id and str(folder_id),
                    "p_name": body.name,
                    "p_restricted": body.restricted,
                    "p_user_ids": [str(user_id) for user_id in body.user_ids],
                },
            )
            .execute()
            .data
        )
    except PostgrestAPIError as error:
        if error.code == UNIQUE_VIOLATION:
            raise HTTPException(409, "Ya hay una carpeta con ese nombre") from error
        raise
    folder = next((f for f in visible_folders(supabase, admin) if f["id"] == saved_id), None)
    if folder is None:
        raise HTTPException(404, "Carpeta no encontrada")
    return folder
