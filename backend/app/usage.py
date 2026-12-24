"""Límites de uso por mes. Los números salen de la tabla `plans`."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from supabase import Client

from app.ai import AIError
from app.auth import AdminDep, SupabaseDep

router = APIRouter(prefix="/companies/{company_id}/usage", tags=["uso"])

type Kind = Literal["questions", "files", "documents"]

NAMES: dict[Kind, str] = {
    "questions": "preguntas",
    "files": "archivos armados",
    "documents": "documentos subidos",
}


class Limit(BaseModel):
    kind: Kind
    used: int
    quota: int


class Usage(BaseModel):
    plan: str
    renews_on: date
    limits: list[Limit]


@router.get("", response_model=Usage)
def get_usage(admin: AdminDep, supabase: SupabaseDep) -> dict:
    rows = supabase.rpc("get_usage", {"p_company_id": admin.company_id}).execute().data
    return {"plan": rows[0]["plan"], "renews_on": rows[0]["renews_on"], "limits": rows}


class LimitReached(HTTPException):
    def __init__(self, message: str) -> None:
        super().__init__(429, message)


@contextmanager
def quota(supabase: Client, company_id: str, kind: Kind) -> Iterator[None]:
    """Descuenta uno del límite del mes. Si lo de adentro falla, lo devuelve.

    No lo devuelve si la IA llegó a trabajar para nada: ver `AIError.counts`. Tampoco si adentro
    se llegó a otro límite, porque para saber que hacía falta también se usó la IA.
    """
    result = (
        supabase.rpc("use_quota", {"p_company_id": company_id, "p_kind": kind}).execute().data[0]
    )
    if not result["allowed"]:
        day = date.fromisoformat(result["renews_on"])
        raise LimitReached(
            f"La empresa llegó al límite de {result['quota']} {NAMES[kind]} por mes."
            f" Se renueva el {day.day}/{day.month}.",
        )
    try:
        yield
    except BaseException as error:
        counts = isinstance(error, LimitReached) or (isinstance(error, AIError) and error.counts)
        if not counts:
            refund(supabase, company_id, kind)
        raise


def refund(supabase: Client, company_id: str, kind: Kind) -> None:
    supabase.rpc("refund_quota", {"p_company_id": company_id, "p_kind": kind}).execute()
