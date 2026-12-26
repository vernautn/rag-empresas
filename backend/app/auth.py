from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase import AuthError, AuthRetryableError, Client

from app.db import get_supabase

bearer = HTTPBearer(auto_error=False)
SupabaseDep = Annotated[Client, Depends(get_supabase)]


@dataclass(frozen=True)
class User:
    id: str
    confirmed_email: str | None


@dataclass(frozen=True)
class Membership:
    company_id: str
    user_id: str
    is_admin: bool


def get_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    supabase: SupabaseDep,
) -> User:
    unauthorized = HTTPException(
        401, "Sesión inválida o vencida", headers={"WWW-Authenticate": "Bearer"}
    )
    if credentials is None or not credentials.credentials:
        raise unauthorized
    try:
        response = supabase.auth.get_user(credentials.credentials)
    except AuthRetryableError as error:
        raise HTTPException(503, "No se pudo validar la sesión") from error
    except AuthError as error:
        raise unauthorized from error
    if response is None:
        raise unauthorized
    user = response.user
    # Un correo sin confirmar no prueba que sea de esa persona.
    confirmed = user.email.lower() if user.email and user.email_confirmed_at else None
    return User(id=user.id, confirmed_email=confirmed)


UserDep = Annotated[User, Depends(get_user)]


def get_membership(
    company_id: UUID, user: UserDep, supabase: SupabaseDep
) -> Membership:
    rows = (
        supabase.table("company_members")
        .select("role")
        .eq("company_id", str(company_id))
        .eq("user_id", user.id)
        .limit(1)
        .execute()
        .data
    )
    if not rows:
        # 404 y no 403, para no revelar qué empresas existen.
        raise HTTPException(404, "Empresa no encontrada")
    return Membership(
        company_id=str(company_id),
        user_id=user.id,
        is_admin=rows[0]["role"] == "admin",
    )


MembershipDep = Annotated[Membership, Depends(get_membership)]


ONLY_ADMINS = "Solo un administrador de la empresa puede hacer esto"


def get_admin(membership: MembershipDep) -> Membership:
    if not membership.is_admin:
        raise HTTPException(403, ONLY_ADMINS)
    return membership


AdminDep = Annotated[Membership, Depends(get_admin)]
