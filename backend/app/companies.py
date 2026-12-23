from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, StringConstraints

from app.auth import SupabaseDep, UserDep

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


@router.post("", status_code=201, response_model=Company)
def create_company(body: NewCompany, user: UserDep, supabase: SupabaseDep) -> dict:
    """Quien la crea queda como administrador."""
    company = (
        supabase.rpc("create_company", {"p_name": body.name, "p_user_id": user.id})
        .execute()
        .data[0]
    )
    return company | {"is_admin": True}


@router.get("", response_model=list[Company])
def list_companies(user: UserDep, supabase: SupabaseDep) -> list[dict]:
    rows = (
        supabase.table("company_members")
        .select("role, companies(id, name)")
        .eq("user_id", user.id)
        .order("created_at")
        .execute()
        .data
    )
    return [row["companies"] | {"is_admin": row["role"] == "admin"} for row in rows]
