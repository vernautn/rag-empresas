from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import AfterValidator, BaseModel, EmailStr
from supabase import Client, PostgrestAPIError

from app.auth import ONLY_ADMINS, AdminDep, Membership, MembershipDep, SupabaseDep, UserDep
from app.companies import Company
from app.db import UNIQUE_VIOLATION

router = APIRouter(tags=["personas"])


type Role = Literal["admin", "member"]


class Person(BaseModel):
    user_id: UUID
    email: str
    role: Role


class NewRole(BaseModel):
    role: Role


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
    invitation = {
        "company_id": admin.company_id,
        "email": body.email,
        "invited_by": admin.user_id,
    }
    try:
        return supabase.table("company_invitations").insert(invitation).execute().data[0]
    except PostgrestAPIError as error:
        if error.code == UNIQUE_VIOLATION:
            raise HTTPException(409, "Esa persona ya está invitada") from error
        raise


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
def remove_member(user_id: UUID, membership: MembershipDep, supabase: SupabaseDep) -> None:
    """Un administrador puede sacar a cualquiera. Los demás, solo irse."""
    _change(supabase, "remove_member", membership, user_id)


@router.patch("/companies/{company_id}/members/{user_id}", status_code=204)
def change_role(user_id: UUID, body: NewRole, admin: AdminDep, supabase: SupabaseDep) -> None:
    _change(supabase, "set_member_role", admin, user_id, p_role=body.role)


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
    return companies[0]


@router.delete("/invitations/{invitation_id}", status_code=204)
def decline_invitation(
    invitation_id: UUID, user: UserDep, supabase: SupabaseDep
) -> None:
    if user.confirmed_email is not None:
        supabase.table("company_invitations").delete().eq("id", str(invitation_id)).eq(
            "email", user.confirmed_email
        ).execute()


# Lo que contestan las funciones de la base, que vuelven a mirar los permisos al hacer el cambio.
REJECTIONS = {
    "forbidden": (403, ONLY_ADMINS),
    "missing": (404, "Esa persona ya no está en la empresa"),
    "last_admin": (
        409,
        "La empresa no puede quedarse sin administrador. Primero hacé administrador a alguien más.",
    ),
}


def _change(
    supabase: Client, function: str, actor: Membership, user_id: UUID, **more: str
) -> None:
    person = {"p_company_id": actor.company_id, "p_user_id": str(user_id)}
    parameters = person | {"p_actor_id": actor.user_id} | more
    result = supabase.rpc(function, parameters).execute().data
    if result != "done":
        status, message = REJECTIONS[result]
        raise HTTPException(status, message)


def _members(supabase: SupabaseDep, company_id: str) -> list[dict]:
    return (
        supabase.rpc("list_company_people", {"p_company_id": company_id}).execute().data
    )
