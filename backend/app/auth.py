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
class Membership:
    company_id: str
    user_id: str


def get_user_id(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    supabase: SupabaseDep,
) -> str:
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
    return response.user.id


def get_membership(
    company_id: UUID,
    user_id: Annotated[str, Depends(get_user_id)],
    supabase: SupabaseDep,
) -> Membership:
    rows = (
        supabase.table("company_members")
        .select("company_id")
        .eq("company_id", str(company_id))
        .eq("user_id", user_id)
        .limit(1)
        .execute()
        .data
    )
    if not rows:
        # 404 y no 403, para no revelar qué empresas existen.
        raise HTTPException(404, "Empresa no encontrada")
    return Membership(company_id=str(company_id), user_id=user_id)


MembershipDep = Annotated[Membership, Depends(get_membership)]
