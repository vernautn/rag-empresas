from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase import AuthError, AuthRetryableError, Client

from app.db import get_supabase

bearer = HTTPBearer(auto_error=False)
SupabaseDep = Annotated[Client, Depends(get_supabase)]


@dataclass(frozen=True)
class User:
    id: str
    confirmed_email: str | None
    is_visitor: bool  # Entró a la demo, sin crear una cuenta.


@dataclass(frozen=True)
class Membership:
    company_id: str
    user_id: str
    is_admin: bool
    is_demo: bool  # La empresa es la de la demo.


ONLY_LOOK = "En la demo podés mirar y preguntar, pero no cambiar nada"


def open_to_visitors[T: Callable](route: T) -> T:
    """Marca lo que no es solo mirar y en la demo igual se puede. Lo que no la lleva, se rechaza."""
    route.open_to_visitors = True
    return route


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
    return User(id=user.id, confirmed_email=confirmed, is_visitor=user.is_anonymous is True)


UserDep = Annotated[User, Depends(get_user)]


def get_membership(
    request: Request, company_id: UUID, user: UserDep, supabase: SupabaseDep
) -> Membership:
    rows = (
        supabase.table("company_members")
        .select("role, companies(is_demo)")
        .eq("company_id", str(company_id))
        .eq("user_id", user.id)
        .limit(1)
        .execute()
        .data
    )
    if not rows:
        # 404 y no 403, para no revelar qué empresas existen.
        raise HTTPException(404, "Empresa no encontrada")
    is_admin, is_demo = rows[0]["role"] == "admin", rows[0]["companies"]["is_demo"]
    # Por la empresa y no por la persona: así tampoco cambia nada quien después cree su cuenta.
    if is_demo and not is_admin and request.method != "GET":
        if not getattr(request.scope["endpoint"], "open_to_visitors", False):
            raise HTTPException(403, ONLY_LOOK)
    return Membership(
        company_id=str(company_id), user_id=user.id, is_admin=is_admin, is_demo=is_demo
    )


MembershipDep = Annotated[Membership, Depends(get_membership)]


ONLY_ADMINS = "Solo un administrador de la empresa puede hacer esto"


def get_admin(membership: MembershipDep) -> Membership:
    if not membership.is_admin:
        raise HTTPException(403, ONLY_ADMINS)
    return membership


AdminDep = Annotated[Membership, Depends(get_admin)]
