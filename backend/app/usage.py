"""Límites de uso por mes. Los números salen de la tabla `plans`."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from supabase import Client

from app.ai import AIError, Tokens, counting_tokens
from app.auth import AdminDep, SupabaseDep

router = APIRouter(prefix="/companies/{company_id}/usage", tags=["uso"])

logger = logging.getLogger(__name__)

type Kind = Literal["questions", "files", "documents", "readings"]
type Operation = Literal["question", "file", "summary", "comparison", "document", "dates"]

NAMES: dict[Kind, str] = {
    "questions": "preguntas",
    "files": "archivos armados",
    "documents": "documentos subidos",
    "readings": "documentos leídos enteros",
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
def quota(supabase: Client, company_id: str, kind: Kind, amount: int = 1) -> Iterator[None]:
    """Descuenta del límite del mes. Si lo de adentro falla, lo devuelve.

    No lo devuelve si la IA llegó a trabajar para nada: ver `AIError.counts`. Tampoco si adentro
    se llegó a otro límite, porque para saber que hacía falta también se usó la IA.
    """
    params = {"p_company_id": company_id, "p_kind": kind, "p_amount": amount}
    result = supabase.rpc("use_quota", params).execute().data[0]
    if not result["allowed"]:
        day = date.fromisoformat(result["renews_on"])
        left = result["remaining"]
        reason = (
            f"A la empresa le queda{'n' * (left > 1)} {left} de {result['quota']} {NAMES[kind]} por"
            f" mes, y esto usa {amount}."
            if 0 < left < amount
            else f"La empresa llegó al límite de {result['quota']} {NAMES[kind]} por mes."
        )
        raise LimitReached(f"{reason} Se renueva el {day.day}/{day.month}.")
    try:
        yield
    except BaseException as error:
        counts = isinstance(error, LimitReached) or (isinstance(error, AIError) and error.counts)
        if not counts:
            refund(supabase, company_id, kind, amount)
        raise


def refund(supabase: Client, company_id: str, kind: Kind, amount: int = 1) -> None:
    params = {"p_company_id": company_id, "p_kind": kind, "p_amount": amount}
    supabase.rpc("refund_quota", params).execute()


@contextmanager
def recorded(supabase: Client, company_id: str, operation: Operation) -> Iterator[None]:
    """Anota cuántos tokens usó la IA en lo de adentro, aunque falle."""
    with counting_tokens() as tokens:
        try:
            yield
        finally:
            record_tokens(supabase, company_id, operation, [tokens])


def record_tokens(
    supabase: Client, company_id: str, operation: Operation, used: list[Tokens]
) -> None:
    """Sirve para ajustar los límites. Si no se puede anotar, lo demás sigue igual."""
    row = {
        "company_id": company_id,
        "operation": operation,
        "input_tokens": sum(tokens.input for tokens in used),
        "output_tokens": sum(tokens.output for tokens in used),
    }
    if not row["input_tokens"]:
        return
    try:
        supabase.table("ai_usage").insert(row).execute()
    except Exception:
        logger.exception("No se pudo anotar el gasto de la IA")
