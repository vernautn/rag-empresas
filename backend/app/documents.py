import logging
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime
from functools import partial
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID, uuid4

from anyio import CapacityLimiter, to_thread
from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from supabase import Client, PostgrestAPIError

from app.ai import AIDep, AIError, GeminiAI, Tokens, counting_tokens
from app.auth import Membership, MembershipDep, SupabaseDep
from app.chunking import split_page
from app.date_finder import find_dates, kept_dates
from app.db import FOREIGN_KEY_VIOLATION, UNIQUE_VIOLATION, connect
from app.extraction import EXTENSIONS, Reading, detect_type, extract_pages, rejection_reason
from app.folders import visible_folders
from app.limits import FILE_TOO_LARGE, MAX_FILE_BYTES, SlowRequest
from app.pages import ExtractionError
from app.sandbox import read_isolated
from app.usage import quota, record_tokens, refund

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/companies/{company_id}/documents", tags=["documentos"])

BUCKET = "documents"
INSERT_BATCH = 500
INTERRUPTED = "Se cortó la lectura porque se reinició el servidor. Volvé a subirlo."
STARTUP_SECONDS = 10  # La base corta a los 8: al dejar de esperar, ya no está cambiando nada.
COLUMNS = (
    "id, filename, mime_type, size_bytes, status, error_message, created_at, uploaded_by, "
    "folder_id, previous_ids, dates_status, more_dates"
)
# Cuántos se procesan a la vez; el resto espera. Es un cupo aparte del que usan los pedidos,
# para que subir muchos documentos juntos no deje a los demás sin respuesta.
_processing = CapacityLimiter(3)
# Ninguna empresa usa todo el cupo: si no, la que sube cien documentos hace esperar a las demás.
_processing_by_company = defaultdict(lambda: CapacityLimiter(2))


class Replacement(BaseModel):
    """La versión nueva de un documento, mientras se lee o si no se pudo. Sigue valiendo la otra."""

    filename: str
    status: Literal["pending", "processing", "failed"]
    error_message: str | None


class Document(BaseModel):
    id: UUID
    filename: str
    mime_type: str
    size_bytes: int
    status: Literal["pending", "processing", "ready", "failed"]
    error_message: str | None
    created_at: datetime
    folder_id: UUID | None  # Sin carpeta, lo ve toda la empresa.
    can_delete: bool  # También si lo puede mover o reemplazar.
    previous_ids: list[UUID] = []  # Las versiones que reemplazó.
    # Si ya se buscaron sus vencimientos. "none": se subió antes de que se buscaran.
    dates_status: Literal["none", "searching", "ready", "failed"]
    more_dates: bool  # Puede tener más de las que se encontraron.
    replacement: Replacement | None = None


class Duplicate(BaseModel):
    """Uno que ya estaba subido, de los que esa persona puede ver."""

    document_id: UUID
    filename: str
    folder_name: str | None
    same_content: bool  # Si no, solo se llama igual.
    can_replace: bool


class Repeated(BaseModel):
    detail: str
    duplicate: Duplicate


class DocumentMove(BaseModel):
    folder_id: UUID | None


@router.post(
    "",
    status_code=202,
    response_model=Document,
    responses={409: {"model": Repeated}},
    dependencies=[SlowRequest],
)
def upload_document(
    file: UploadFile,
    membership: MembershipDep,
    supabase: SupabaseDep,
    ai: AIDep,
    background_tasks: BackgroundTasks,
    folder_id: Annotated[UUID | None, Form()] = None,
    replaces: Annotated[UUID | None, Form()] = None,
    keep_both: Annotated[bool, Form()] = False,
) -> dict | JSONResponse:
    """Si ya hay uno igual o con ese nombre no sube nada y responde 409, para que la persona elija.

    Con `replaces`, es una versión nueva de ese documento: va a su carpeta y toma su lugar recién
    cuando está leída.
    """
    filename = (file.filename or "").replace("\\", "/").rpartition("/")[2]
    filename = filename.replace("\x00", "").strip()
    if not filename or len(filename) > 255:
        raise HTTPException(422, "El nombre del archivo no es válido")

    content = file.file.read(MAX_FILE_BYTES + 1)
    if not content:
        raise HTTPException(422, "El archivo está vacío")
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(413, FILE_TOO_LARGE)
    mime_type = detect_type(filename, content)
    if mime_type is None:
        raise HTTPException(415, rejection_reason(filename, content))
    if replaces:
        replaced = _find_own_document(supabase, membership, replaces)
    else:
        _require_folder(supabase, membership, folder_id)
    content_hash = sha256(content).hexdigest()
    by_name = not (replaces or keep_both)
    if repeated := _find_duplicate(
        supabase, membership, filename, content_hash, by_name, folder_id
    ):
        return JSONResponse(repeated.model_dump(mode="json"), 409)
    if replaces:  # La anterior que falló, si hay.
        _discard_replacement(supabase, membership, replaces)

    document_id = str(uuid4())
    storage_path = f"{membership.company_id}/{document_id}.{EXTENSIONS[mime_type]}"
    row = {
        "id": document_id,
        "company_id": membership.company_id,
        "uploaded_by": membership.user_id,
        "folder_id": None if replaces or folder_id is None else str(folder_id),
        "filename": filename,
        "mime_type": mime_type,
        "size_bytes": len(content),
        "storage_path": storage_path,
        "content_hash": content_hash,
        "replaces": replaces and str(replaces),
    }
    with quota(supabase, membership.company_id, "documents"):
        try:
            document = supabase.table("documents").insert(row).execute().data[0]
        except PostgrestAPIError as error:
            if replaces and error.code == UNIQUE_VIOLATION:
                raise HTTPException(
                    409, "Ya se está reemplazando ese documento. Esperá a que termine."
                ) from error
            if replaces and error.code == FOREIGN_KEY_VIOLATION:
                raise HTTPException(404, "Documento no encontrado") from error
            raise
    files = supabase.storage.from_(BUCKET)
    upload = {"p_document_id": document_id}
    try:
        files.upload(storage_path, content, {"content-type": mime_type})
        # Recién ahora aparece en la lista y queda anotado en el registro.
        if not supabase.rpc("finish_upload", upload).execute().data:
            raise RuntimeError("Otro servidor lo dio por perdido al arrancar")
    except Exception as error:
        logger.exception("No se pudo guardar el documento %s", document_id)
        files.remove([storage_path])
        # Si ya figuraba como fallido, el cupo lo devolvió otro servidor al arrancar.
        if supabase.rpc("cancel_upload", upload).execute().data != "failed":
            refund(supabase, membership.company_id, "documents")
        raise HTTPException(502, "No se pudo guardar el archivo") from error

    background_tasks.add_task(_process_in_turn, supabase, ai, document)
    document |= {"status": "pending"}
    if replaces:
        return _for_user(replaced | {"replacement": document}, membership)
    return _for_user(document, membership)


@router.get("", response_model=list[Document])
def list_documents(
    membership: MembershipDep,
    supabase: SupabaseDep,
    limit: Annotated[int, Query(ge=1, le=1000)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict]:
    documents = (
        supabase.table("documents")
        .select(COLUMNS)
        .eq("company_id", membership.company_id)
        .neq("status", "uploading")
        .is_("replaces", "null")
        .or_(_visible(supabase, membership))
        .order("created_at", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
        .data
    )
    # De toda la empresa, pero se muestran solo las de los documentos que esa persona ve.
    replacements = (
        supabase.table("documents")
        .select("replaces, filename, status, error_message")
        .eq("company_id", membership.company_id)
        .neq("status", "uploading")
        .not_.is_("replaces", "null")
        .execute()
        .data
    )
    by_document = {row["replaces"]: row for row in replacements}
    return [
        _for_user(document | {"replacement": by_document.get(document["id"])}, membership)
        for document in documents
    ]


@router.patch("/{document_id}", response_model=Document)
def move_document(
    document_id: UUID, body: DocumentMove, membership: MembershipDep, supabase: SupabaseDep
) -> dict:
    _find_own_document(supabase, membership, document_id)
    _require_folder(supabase, membership, body.folder_id)
    moved = (
        supabase.rpc(
            "move_document",
            {
                "p_company_id": membership.company_id,
                "p_document_id": str(document_id),
                "p_folder_id": body.folder_id and str(body.folder_id),
                "p_actor_id": membership.user_id,
            },
        )
        .execute()
        .data
    )
    if not moved:
        raise HTTPException(404, "Documento no encontrado")
    return _for_user(moved[0], membership)


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: UUID, membership: MembershipDep, supabase: SupabaseDep
) -> None:
    document = _find_own_document(supabase, membership, document_id)
    # Primero el archivo: si falla, el documento sigue en la lista y se puede reintentar.
    try:
        supabase.storage.from_(BUCKET).remove([document["storage_path"]])
    except Exception as error:
        logger.exception("No se pudo borrar el archivo de %s", document_id)
        raise HTTPException(502, "No se pudo borrar el archivo. Probá de nuevo.") from error
    deleted = (
        supabase.rpc(
            "delete_document",
            {
                "p_company_id": membership.company_id,
                "p_document_id": str(document_id),
                "p_actor_id": membership.user_id,
            },
        )
        .execute()
        .data
    )
    id = str(document_id)
    if not deleted and current_documents(supabase, membership, [id]) != [id]:
        # Justo terminó de reemplazarse: queda la versión nueva, que no es la que se quiso borrar.
        raise HTTPException(409, "Se acaba de reemplazar por una versión nueva. Actualizá la lista.")
    delete_leftover_files(supabase)  # Si se estaba reemplazando, el de la versión nueva.


@router.delete("/{document_id}/replacement", status_code=204)
def discard_replacement(
    document_id: UUID, membership: MembershipDep, supabase: SupabaseDep
) -> None:
    """Descarta la versión nueva que no se pudo leer. Una que todavía se está leyendo, no."""
    _find_own_document(supabase, membership, document_id)
    _discard_replacement(supabase, membership, document_id)


@router.post("/{document_id}/dates", status_code=202)
def search_dates(
    document_id: UUID,
    membership: MembershipDep,
    supabase: SupabaseDep,
    ai: AIDep,
    background: BackgroundTasks,
) -> None:
    """Busca los vencimientos de uno que falló, o que se subió antes de que se buscaran."""
    document = _find_own_document(supabase, membership, document_id)
    started = (
        supabase.table("documents")
        .update({"dates_status": "searching"})
        .eq("id", document["id"])
        .eq("status", "ready")
        .in_("dates_status", ["none", "failed"])
        .execute()
        .data
    )
    if started:
        background.add_task(
            _find_dates_in_turn, supabase, ai, membership.company_id, document["id"]
        )


def _discard_replacement(supabase: Client, membership: Membership, document_id: UUID) -> None:
    document = {"p_company_id": membership.company_id, "p_document_id": str(document_id)}
    if supabase.rpc("discard_replacement", document).execute().data:
        delete_leftover_files(supabase)


def _find_duplicate(
    supabase: Client,
    membership: Membership,
    filename: str,
    content_hash: str,
    by_name: bool,
    folder_id: UUID | None,
) -> Repeated | None:
    found = (
        supabase.rpc(
            "find_duplicate",
            {
                "p_company_id": membership.company_id,
                "p_user_id": membership.user_id,
                "p_filename": filename,
                "p_content_hash": content_hash,
                "p_same_name": by_name,
                "p_folder_id": folder_id and str(folder_id),
            },
        )
        .execute()
        .data
    )
    if not found:
        return None
    duplicate = Duplicate(
        document_id=found[0]["id"],
        filename=found[0]["filename"],
        folder_name=found[0]["folder_name"],
        same_content=found[0]["same_content"],
        can_replace=_can_delete(found[0], membership),
    )
    where = f" en la carpeta {duplicate.folder_name}" if duplicate.folder_name else ""
    detail = (
        f"Ese archivo ya está subido como «{duplicate.filename}»{where}"
        if duplicate.same_content
        else f"Ya hay un documento que se llama «{duplicate.filename}»{where}"
    )
    return Repeated(detail=detail, duplicate=duplicate)


def current_documents(
    supabase: Client, membership: Membership, document_ids: list[str] | None
) -> list[str] | None:
    """Los elegidos para un chat, con la versión de hoy de cada uno."""
    if document_ids is None:
        return None
    chosen = {"p_company_id": membership.company_id, "p_document_ids": document_ids}
    return supabase.rpc("current_documents", chosen).execute().data


def _visible(supabase: Client, membership: Membership) -> str:
    """Filtro de los documentos que esa persona puede ver."""
    ids = ",".join(folder["id"] for folder in visible_folders(supabase, membership))
    return "folder_id.is.null" + (f",folder_id.in.({ids})" if ids else "")


def _require_folder(
    supabase: Client, membership: Membership, folder_id: UUID | None
) -> None:
    """Una carpeta que no puede ver responde igual que una que no existe."""
    if folder_id and str(folder_id) not in {
        folder["id"] for folder in visible_folders(supabase, membership)
    }:
        raise HTTPException(404, "Carpeta no encontrada")


def _find_own_document(
    supabase: Client, membership: Membership, document_id: UUID
) -> dict:
    """Documento que esa persona puede mover, reemplazar o borrar."""
    rows = (
        supabase.table("documents")
        .select(f"{COLUMNS}, storage_path")
        .eq("id", str(document_id))
        .eq("company_id", membership.company_id)
        .neq("status", "uploading")
        .is_("replaces", "null")
        .or_(_visible(supabase, membership))
        .execute()
        .data
    )
    if not rows:
        raise HTTPException(404, "Documento no encontrado")
    if not _can_delete(rows[0], membership):
        raise HTTPException(403, "Solo puede hacerlo quien lo subió o un administrador")
    return rows[0]


def _can_delete(document: dict, membership: Membership) -> bool:
    return membership.is_admin or document["uploaded_by"] == membership.user_id


def _for_user(document: dict, membership: Membership) -> dict:
    return document | {"can_delete": _can_delete(document, membership)}


def delete_leftover_files(supabase: Client) -> None:
    """Los que ya no son de ningún documento. Si no puede, quedan anotados para la próxima vez."""
    try:
        pending = supabase.table("files_to_delete")
        paths = [r["storage_path"] for r in pending.select("storage_path").limit(50).execute().data]
        if paths:
            supabase.storage.from_(BUCKET).remove(paths)
            supabase.table("files_to_delete").delete().in_("storage_path", paths).execute()
    except Exception:
        logger.exception("No se pudieron borrar los archivos que sobran")


def fail_interrupted() -> None:
    """Al arrancar, da por fallido lo que quedó sin leer. Si no puede, el servidor prende igual."""
    try:
        supabase = connect(STARTUP_SECONDS)
        failed = (
            supabase.rpc("fail_interrupted_documents", {"p_message": INTERRUPTED}).execute().data
        )
        supabase.table("documents").update({"dates_status": "failed"}).eq(
            "dates_status", "searching"
        ).execute()
    except Exception:  # La base todavía no responde, o le falta la migración.
        logger.exception("No se pudo revisar qué quedó a medio leer. Sigue así hasta otro arranque.")
        return
    if failed:
        logger.warning("Documentos que quedaron a medio leer y pasaron a fallidos: %s", failed)
    delete_leftover_files(supabase)


async def _process_in_turn(supabase: Client, ai: GeminiAI, document: dict) -> None:
    async with _processing_by_company[document["company_id"]]:
        await to_thread.run_sync(process_document, supabase, ai, document, limiter=_processing)
    await _find_dates_in_turn(supabase, ai, document["company_id"], document["id"])


async def _find_dates_in_turn(
    supabase: Client, ai: GeminiAI, company_id: str, document_id: str
) -> None:
    async with _processing_by_company[company_id]:
        await to_thread.run_sync(find_dates, supabase, ai, document_id, limiter=_processing)


def process_document(supabase: Client, ai: GeminiAI, document: dict) -> None:
    """Guarda los fragmentos con su embedding. Siempre intenta dejar un estado final."""
    document_id = document["id"]
    ai_answered = False
    tokens: list[Tokens] = []
    unread_images = 0

    def ask_ai[T](method: Callable[..., T], *arguments: object) -> T:
        """Anota si la IA contestó algo: entonces el documento cuenta, falle lo que falle después."""
        nonlocal ai_answered
        try:
            # Acá adentro, porque las páginas se leen en otros hilos.
            with counting_tokens() as used:
                tokens.append(used)
                result = method(*arguments)
        except AIError as error:
            # Acá y no al final: se leen varias páginas a la vez, y sale el error de una sola.
            if error.counts:
                ai_answered = True
            raise
        ai_answered = True
        return result

    def read(content: bytes, mime_type: str) -> Reading:
        nonlocal unread_images
        reading = read_isolated(content, mime_type)
        unread_images = reading.unread_images
        return reading

    def set_status(status: str, error_message: str | None = None) -> bool:
        """Dice si lo cambió. No puede si lo borraron, ni si ya terminó: otro servidor arrancó
        mientras tanto, lo dio por perdido y devolvió su cupo.
        """
        updated = (
            supabase.table("documents")
            .update({"status": status, "error_message": error_message})
            .eq("id", document_id)
            .in_("status", ["pending", "processing"])
            .execute()
            .data
        )
        return bool(updated)

    def current_status() -> str | None:
        """None si lo borraron."""
        found = supabase.table("documents").select("status").eq("id", document_id).execute().data
        return found[0]["status"] if found else None

    def fail(message: str) -> None:
        """Si la IA no contestó nada, además devuelve el cupo."""
        changed = set_status("failed", message)
        # Si no lo cambió y sigue estando, otro servidor ya devolvió su cupo. Si además lo borraron,
        # no se distingue y se devuelve uno de más: tienen que coincidir dos servidores.
        if not ai_answered and (changed or current_status() is None):
            refund(supabase, document["company_id"], "documents")

    def delete_chunks() -> None:
        supabase.table("document_chunks").delete().eq("document_id", document_id).execute()

    try:
        if not set_status("processing"):
            return
        # Se vuelve a bajar en vez de guardarlo en memoria mientras espera su turno.
        content = supabase.storage.from_(BUCKET).download(document["storage_path"])
        chunks = [
            (page.number, chunk)
            for page in extract_pages(
                content, document["mime_type"], partial(ask_ai, ai.transcribe), read
            )
            for chunk in split_page(page)
        ]
        embeddings = ask_ai(
            ai.embed_documents, document["filename"], [chunk for _, chunk in chunks]
        )
        rows = [
            {
                "document_id": document_id,
                "company_id": document["company_id"],
                "chunk_index": index,
                "page_number": page_number,
                "content": chunk,
                "embedding": embedding,
            }
            for index, ((page_number, chunk), embedding) in enumerate(
                zip(chunks, embeddings, strict=True)
            )
        ]
        for start in range(0, len(rows), INSERT_BATCH):
            supabase.table("document_chunks").insert(
                rows[start : start + INSERT_BATCH]
            ).execute()
        details = {"unread_images": unread_images, "dates_status": "searching"}
        supabase.table("documents").update(details).eq("id", document_id).execute()
        kept = kept_dates(supabase, document["replaces"], rows) if document["replaces"] else []
        # Si es una versión nueva, acá toma el lugar de la anterior.
        params = {"p_document_id": document_id, "p_kept": kept}
        if not supabase.rpc("finish_reading", params).execute().data:
            delete_chunks()
        elif document["replaces"]:
            delete_leftover_files(supabase)
    except ExtractionError as error:  # Cuenta igual: falló por el archivo.
        set_status("failed", str(error))
    except AIError as error:
        fail(str(error))
    except Exception:
        logger.exception("Falló el procesamiento del documento %s", document_id)
        # Primero el estado: si falla la limpieza, el documento igual queda como fallido.
        fail("Error interno al procesar el documento.")
        if current_status() != "ready":  # Lo está si solo se perdió la confirmación.
            delete_chunks()
    finally:
        record_tokens(supabase, document["company_id"], "document", tokens)
