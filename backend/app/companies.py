from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, StringConstraints

from app.auth import SupabaseDep, get_user_id

router = APIRouter(prefix="/companies", tags=["empresas"])
UserIdDep = Annotated[str, Depends(get_user_id)]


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


@router.post("", status_code=201, response_model=Company)
def create_company(body: NewCompany, user_id: UserIdDep, supabase: SupabaseDep) -> dict:
    """Quien la crea queda como administrador."""
    return (
        supabase.rpc("create_company", {"p_name": body.name, "p_user_id": user_id})
        .execute()
        .data[0]
    )


@router.get("", response_model=list[Company])
def list_companies(user_id: UserIdDep, supabase: SupabaseDep) -> list[dict]:
    rows = (
        supabase.table("company_members")
        .select("companies(id, name)")
        .eq("user_id", user_id)
        .order("created_at")
        .execute()
        .data
    )
    return [row["companies"] for row in rows]
