"""Busca las fechas importantes de un documento ya leído. Quedan a confirmar por una persona."""

import logging
from datetime import date

from supabase import Client, PostgrestAPIError

from app.ai import AIError, FoundDate, GeminiAI
from app.date_text import calculated_dates, dates_in, has_dates, says_when, today
from app.db import FOREIGN_KEY_VIOLATION
from app.usage import recorded
from app.whole_documents import WholeDocument, in_reading_order, read_chunks, squash, trim

logger = logging.getLogger(__name__)

MAX_DATES = 20
MAX_CHARS = 60_000  # Lo que se le manda a la IA: alcanza para unas 20 páginas llenas de fechas.
MAX_YEARS = 60


def find_dates(supabase: Client, ai: GeminiAI, document_id: str) -> None:
    """Si falla, el documento sirve igual y se puede volver a buscar."""
    status, more = "failed", False
    try:
        rows = (
            supabase.table("documents")
            .select("company_id, filename")
            .eq("id", document_id)
            .eq("status", "ready")
            .eq("dates_status", "searching")
            .execute()
            .data
        )
        if not rows:  # No se pudo leer, o ya lo borraron.
            return
        [document] = rows
        chunks = read_chunks(supabase, document["company_id"], [document_id])
        whole = _whole(document_id, document["filename"], chunks)
        with recorded(supabase, document["company_id"], "dates"):
            found, more = _search(ai, whole, today())
        _save(supabase, document["company_id"], document_id, found)
        status = "ready"
    except AIError as error:
        logger.warning("No se buscaron las fechas del documento %s: %s", document_id, error)
    except Exception:
        logger.exception("No se pudieron buscar las fechas del documento %s", document_id)
    try:
        supabase.table("documents").update({"dates_status": status, "more_dates": more}).eq(
            "id", document_id
        ).execute()
    except Exception:  # Sigue como "buscando" hasta que se vuelva a prender el servidor.
        logger.exception("No se pudo guardar cómo terminó la búsqueda de fechas")


def kept_dates(supabase: Client, old_id: str, rows: list[dict]) -> list[dict]:
    """Las fechas ya revisadas de la versión anterior que la nueva, con esos fragmentos, sigue
    diciendo igual. Con la página donde están ahora.
    """
    new = _whole("", "", [row | {"id": row["chunk_index"], "document_id": ""} for row in rows])
    old = (
        supabase.table("document_dates")
        .select("id, quote, start_quote")
        .eq("document_id", old_id)
        .neq("status", "proposed")
        .execute()
        .data
    )
    kept = []
    for row in old:
        passage = new.find(row["quote"])
        if passage and (not row["start_quote"] or new.find(row["start_quote"])):
            kept.append({"id": row["id"], "page_number": passage.fragment["page_number"]})
    return kept


def _whole(document_id: str, filename: str, chunks: list[dict]) -> WholeDocument:
    return WholeDocument(document_id, filename, in_reading_order(chunks, {document_id: filename}))


def _search(ai: GeminiAI, document: WholeDocument, now: date) -> tuple[list[dict], bool]:
    """Las fechas comprobadas, y si puede haber más."""
    parts = [f for f in document.fragments if has_dates(f["content"])]
    chosen, size = set(), 0
    # Si no entran todas, primero las que hablan de un vencimiento: una planilla tiene mil fechas.
    for index in sorted(range(len(parts)), key=lambda i: not says_when(parts[i]["content"])):
        size += len(parts[index]["content"])
        if size > MAX_CHARS:
            break
        chosen.add(index)
    if not chosen:
        return [], False

    found: list[dict] = []
    for proposal in ai.find_dates(now, [parts[index] for index in sorted(chosen)]):
        item = _check(proposal, document, now)
        if item and not any(_same(item, other) for other in found):
            found.append(item)
    return found[:MAX_DATES], len(found) > MAX_DATES or len(chosen) < len(parts)


def _check(proposal: FoundDate, document: WholeDocument, now: date) -> dict | None:
    """None si la frase no está tal cual, o si de ella no sale esa fecha."""
    quote, start_quote = trim(proposal.quote), trim(proposal.start_quote)
    passage = document.find(quote)
    if not passage or (start_quote and not document.find(start_quote)):
        return None
    try:
        due_on = date.fromisoformat(proposal.date)
    except ValueError:
        return None
    calculated = due_on not in dates_in(quote)
    if calculated:
        # La cuenta vale la de acá. La IA puede contar un día de menos: "hasta el día anterior".
        near = [
            other
            for other in calculated_dates(f"{quote}\n{start_quote}")
            if abs((other - due_on).days) <= 1
        ]
        if not near:
            return None
        due_on = min(near, key=lambda other: abs((other - due_on).days))
    # La otra frase se muestra solo si con la primera no alcanza.
    needs_start = calculated and due_on not in calculated_dates(quote)
    if not now <= due_on <= now.replace(year=now.year + MAX_YEARS, day=1):
        return None
    return {
        "due_on": due_on.isoformat(),
        "found_on": due_on.isoformat(),
        "title": " ".join(proposal.title.replace("\x00", "").split())[:120] or "Vencimiento",
        "quote": quote,
        "start_quote": start_quote if needs_start else None,
        "calculated": calculated,
        "page_number": passage.fragment["page_number"],
    }


def _same(one: dict, other: dict) -> bool:
    """La misma fecha, sacada de la misma frase o de un pedazo de ella."""
    quotes = squash(one["quote"]), squash(other["quote"])
    return one["found_on"] == other["found_on"] and (
        quotes[0] in quotes[1] or quotes[1] in quotes[0]
    )


def _save(supabase: Client, company_id: str, document_id: str, found: list[dict]) -> None:
    table = supabase.table("document_dates")
    known = (
        table.select("id, found_on, quote, status").eq("document_id", document_id).execute().data
    )
    new = []
    for item in found:
        if any(_same(item, other) for other in known):
            continue
        # La versión nueva lo dice con otras palabras, pero es la fecha que ya habían confirmado.
        again = next(
            (d for d in known if d["status"] == "review" and d["found_on"] == item["found_on"]),
            None,
        )
        if again:
            known.remove(again)
            changes = {key: item[key] for key in ("quote", "start_quote", "calculated", "page_number")}
            supabase.table("document_dates").update(
                changes | {"status": "confirmed", "review_by": None}
            ).eq("id", again["id"]).eq("status", "review").execute()
        else:
            new.append(item | {"company_id": company_id, "document_id": document_id})
    if new:
        try:
            supabase.table("document_dates").insert(new).execute()
        except PostgrestAPIError as error:
            if error.code != FOREIGN_KEY_VIOLATION:  # Mientras tanto lo borraron o reemplazaron.
                raise
