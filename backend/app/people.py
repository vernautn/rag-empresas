from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import AfterValidator, BaseModel, EmailStr

from app.auth import AdminDep, MembershipDep, SupabaseDep, UserDep
from app.companies import Company

router = APIRouter(tags=["personas"])


class Person(BaseModel):
    user_id: UUID
    email: str
    role: Literal["admin", "member"]


class Invitation(BaseModel):
    id: UUID
    email: str


class People(BaseModel):
    members: list[Person]
    invitations: list[Invitation]


class NewInvitation(BaseModel):
    email: Annotated[EmailStr, AfterValidator(str.lower)]


class ReceivedInvitation(BaseModel):
    id: UUID
    company_name: str


@router.get("/companies/{company_id}/people", response_model=People)
def list_people(membership: MembershipDep, supabase: SupabaseDep) -> dict:
    invitations = []
    if membership.is_admin:
        invitations = (
            supabase.table("company_invitations")
            .select("id, email")
            .eq("company_id", membership.company_id)
            .order("created_at")
            .execute()
            .data
        )
    return {
        "members": _members(supabase, membership.company_id),
        "invitations": invitations,
    }


@router.post(
    "/companies/{company_id}/invitations", status_code=201, response_model=Invitation
)
def invite(body: NewInvitation, admin: AdminDep, supabase: SupabaseDep) -> dict:
    if any(p["email"] == body.email for p in _members(supabase, admin.company_id)):
        raise HTTPException(409, "Esa persona ya es parte de la empresa")
    table = supabase.table("company_invitations")
    invited = (
        table.select("id")
        .eq("company_id", admin.company_id)
        .eq("email", body.email)
        .execute()
        .data
    )
    if invited:
        raise HTTPException(409, "Esa persona ya está invitada")
    return (
        supabase.table("company_invitations")
        .insert(
            {
                "company_id": admin.company_id,
                "email": body.email,
                "invited_by": admin.user_id,
            }
        )
        .execute()
        .data[0]
    )


@router.delete(
    "/companies/{company_id}/invitations/{invitation_id}", status_code=204
)
def cancel_invitation(
    invitation_id: UUID, admin: AdminDep, supabase: SupabaseDep
) -> None:
    supabase.table("company_invitations").delete().eq("id", str(invitation_id)).eq(
        "company_id", admin.company_id
    ).execute()


@router.delete("/companies/{company_id}/members/{user_id}", status_code=204)
def remove_member(user_id: UUID, admin: AdminDep, supabase: SupabaseDep) -> None:
    # Solo saca miembros comunes: así la empresa nunca se queda sin administrador.
    removed = (
        supabase.table("company_members")
        .delete()
        .eq("company_id", admin.company_id)
        .eq("user_id", str(user_id))
        .eq("role", "member")
        .execute()
        .data
    )
    if not removed:
        raise HTTPException(404, "No se encontró a esa persona entre los miembros")


@router.get("/invitations", response_model=list[ReceivedInvitation])
def list_received_invitations(user: UserDep, supabase: SupabaseDep) -> list[dict]:
    if user.confirmed_email is None:
        return []
    rows = (
        supabase.table("company_invitations")
        .select("id, companies(name)")
        .eq("email", user.confirmed_email)
        .order("created_at")
        .execute()
        .data
    )
    return [{"id": r["id"], "company_name": r["companies"]["name"]} for r in rows]


@router.post("/invitations/{invitation_id}/accept", response_model=Company)
def accept_invitation(
    invitation_id: UUID, user: UserDep, supabase: SupabaseDep
) -> dict:
    companies = []
    if user.confirmed_email is not None:
        companies = (
            supabase.rpc(
                "accept_company_invitation",
                {
                    "p_invitation_id": str(invitation_id),
                    "p_user_id": user.id,
                    "p_email": user.confirmed_email,
                },
            )
            .execute()
            .data
        )
    if not companies:
        raise HTTPException(404, "Esa invitación ya no está disponible")
    return companies[0] | {"is_admin": False}


@router.delete("/invitations/{invitation_id}", status_code=204)
def decline_invitation(
    invitation_id: UUID, user: UserDep, supabase: SupabaseDep
) -> None:
    if user.confirmed_email is not None:
        supabase.table("company_invitations").delete().eq("id", str(invitation_id)).eq(
            "email", user.confirmed_email
        ).execute()


def _members(supabase: SupabaseDep, company_id: str) -> list[dict]:
    return (
        supabase.rpc("list_company_people", {"p_company_id": company_id}).execute().data
    )
