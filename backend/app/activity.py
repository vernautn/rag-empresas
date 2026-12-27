"""Registro de actividad. Acá solo se lee: anotan las funciones de la base que hacen cada cambio."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.auth import AdminDep, SupabaseDep

router = APIRouter(prefix="/companies/{company_id}/activity", tags=["actividad"])

PAGE = 50

type Action = Literal[
    "company_created",
    "member_joined",
    "member_left",
    "member_removed",
    "admin_granted",
    "admin_revoked",
    "document_uploaded",
    "document_replaced",
    "document_moved",
    "document_deleted",
]


class Entry(BaseModel):
    id: int
    happened_at: datetime
    action: Action
    actor_email: str
    document_name: str | None
    previous_name: str | None  # El que reemplazó.
    from_folder: str | None
    to_folder: str | None
    person_email: str | None


class Page(BaseModel):
    entries: list[Entry]
    next: int | None  # Para pedir la página que sigue, como `before`.


class Participant(BaseModel):
    user_id: UUID
    email: str


class Summary(BaseModel):
    since: datetime
    people: list[Participant]


@router.get("", response_model=Page)
def list_activity(
    admin: AdminDep,
    supabase: SupabaseDep,
    person_id: UUID | None = None,
    action: Action | None = None,
    before: Annotated[int | None, Query(ge=1, lt=2**63)] = None,
) -> dict:
    query = supabase.table("activity").select("*").eq("company_id", admin.company_id)
    if person_id:  # Lo que hizo y lo que le hicieron.
        query = query.or_(f"actor_id.eq.{person_id},person_id.eq.{person_id}")
    if action:
        query = query.eq("action", action)
    if before:
        query = query.lt("id", before)
    found = query.order("id", desc=True).limit(PAGE + 1).execute().data
    entries = found[:PAGE]
    return {"entries": entries, "next": entries[-1]["id"] if len(found) > PAGE else None}


@router.get("/summary", response_model=Summary)
def get_activity_summary(admin: AdminDep, supabase: SupabaseDep) -> dict:
    """Desde cuándo hay registro y por quiénes se puede filtrar."""
    company = supabase.table("companies").select("activity_since").eq("id", admin.company_id)
    people = supabase.rpc("list_activity_people", {"p_company_id": admin.company_id})
    return {
        "since": company.execute().data[0]["activity_since"],
        "people": people.execute().data,
    }
