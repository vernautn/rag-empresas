"""Fechas importantes de los documentos: una persona las confirma, y recién entonces avisan."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, Field
from supabase import Client

from app.auth import AdminDep, Membership, MembershipDep, SupabaseDep, open_to_visitors
from app.conversations import ShortText
from app.date_text import today

router = APIRouter(prefix="/companies/{company_id}", tags=["vencimientos"])

type DateId = Annotated[int, Path(ge=1, le=2**63 - 1)]
type Days = Annotated[int, Field(ge=0, le=365)]


class DocumentDate(BaseModel):
    id: int
    document_id: UUID
    filename: str
    due_on: date
    title: str
    quote: str
    start_quote: str | None  # La frase con la fecha de partida, si estaba en otro lado.
    calculated: bool
    page_number: int | None
    status: Literal["proposed", "confirmed", "review"]
    notice_days: int | None  # Nulo: los de la empresa.
    can_edit: bool
    alert: bool  # Avisa hoy, y esa persona todavía no lo marcó como visto.


class Dates(BaseModel):
    today: date
    notice_days: int
    dates: list[DocumentDate]


class DateReview(BaseModel):
    """Lo que no viene, queda como estaba."""

    status: Literal["confirmed", "dismissed"]
    due_on: Annotated[date, Field(ge=date(2000, 1, 1), le=date(2200, 1, 1))] = None
    title: Annotated[ShortText, Field(max_length=120)] = None
    notice_days: Days | None = None


class SeenDates(BaseModel):
    date_ids: Annotated[list[Annotated[int, Field(ge=1, le=2**63 - 1)]], Field(max_length=1000)]


class NoticeDays(BaseModel):
    days: Days


@router.get("/dates", response_model=Dates)
def list_dates(membership: MembershipDep, supabase: SupabaseDep) -> dict:
    company = supabase.table("companies").select("notice_days").eq("id", membership.company_id)
    return {
        "today": today(),
        "notice_days": company.execute().data[0]["notice_days"],
        "dates": supabase.rpc("visible_dates", _whose(membership)).execute().data,
    }


@router.patch("/dates/{date_id}", status_code=204)
def review_date(
    date_id: DateId, body: DateReview, membership: MembershipDep, supabase: SupabaseDep
) -> None:
    """Confirma una fecha, la corrige o la descarta."""
    visible = supabase.rpc("visible_dates", _whose(membership)).execute().data
    [found] = [row for row in visible if row["id"] == date_id] or [None]
    if not found:
        raise HTTPException(404, "Fecha no encontrada")
    if not found["can_edit"]:
        raise HTTPException(403, "Solo puede hacerlo quien subió el documento o un administrador")
    changes = body.model_dump(mode="json", exclude_unset=True) | {"review_by": None}
    supabase.table("document_dates").update(changes).eq("id", date_id).eq(
        "company_id", membership.company_id
    ).execute()


@router.post("/dates/seen", status_code=204)
@open_to_visitors
def see_dates(body: SeenDates, membership: MembershipDep, supabase: SupabaseDep) -> None:
    """No vuelven a avisarle a esa persona, ni en otro navegador."""
    supabase.rpc("see_dates", _whose(membership) | {"p_date_ids": body.date_ids}).execute()


@router.put("/notice-days", status_code=204)
def set_notice_days(body: NoticeDays, admin: AdminDep, supabase: SupabaseDep) -> None:
    """Con cuánta anticipación se avisa, si la fecha no tiene la suya."""
    supabase.table("companies").update({"notice_days": body.days}).eq(
        "id", admin.company_id
    ).execute()


def confirmed_dates(supabase: Client, membership: Membership) -> list[dict]:
    """Las que puede ver esa persona, por fecha."""
    visible = supabase.rpc("visible_dates", _whose(membership)).execute().data
    return [row for row in visible if row["status"] == "confirmed"]


def _whose(membership: Membership) -> dict:
    return {
        "p_company_id": membership.company_id,
        "p_user_id": membership.user_id,
        "p_today": today().isoformat(),
    }
