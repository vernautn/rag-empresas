from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints

from app.auth import ONLY_LOOK, SupabaseDep, UserDep
from app.demo import join_demo

router = APIRouter(prefix="/companies", tags=["empresas"])


class NewCompany(BaseModel):
    name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00]*$"
        ),
    ]


class Company(BaseModel):
    id: UUID
    name: str
    is_admin: bool  # Si el usuario la administra.
    only_look: bool = False  # Es la demo: puede mirar y preguntar, pero no cambiar nada.


@router.post("", status_code=201, response_model=Company)
def create_company(body: NewCompany, user: UserDep, supabase: SupabaseDep) -> dict:
    """Quien la crea queda como administrador."""
    if user.is_visitor:
        raise HTTPException(403, ONLY_LOOK)
    created = (
        supabase.rpc("create_company", {"p_name": body.name, "p_user_id": user.id})
        .execute()
        .data
    )
    if not created:
        raise HTTPException(409, "Llegaste al máximo de empresas que puede crear una persona")
    return created[0] | {"is_admin": True}


@router.get("", response_model=list[Company])
def list_companies(user: UserDep, supabase: SupabaseDep) -> list[dict]:
    if user.is_visitor:
        join_demo(supabase, user.id)
    rows = (
        supabase.table("company_members")
        .select("role, companies(id, name, is_demo)")
        .eq("user_id", user.id)
        .order("created_at")
        .execute()
        .data
    )
    return [_for_user(row["companies"], is_admin=row["role"] == "admin") for row in rows]


def _for_user(company: dict, is_admin: bool) -> dict:
    return company | {"is_admin": is_admin, "only_look": company["is_demo"] and not is_admin}
