import logging
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime
from functools import partial
from typing import Annotated, Literal
from uuid import UUID, uuid4

from anyio import CapacityLimiter, to_thread
from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from supabase import Client

from app.ai import AIDep, AIError, GeminiAI
from app.auth import Membership, MembershipDep, SupabaseDep
from app.chunking import split_page
from app.db import connect
from app.extraction import EXTENSIONS, detect_type, extract_pages, rejection_reason
from app.folders import visible_folders
from app.limits import FILE_TOO_LARGE, MAX_FILE_BYTES, SlowRequest
from app.pages import ExtractionError
from app.sandbox import read_isolated
from app.usage import quota, refund

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/companies/{company_id}/documents", tags=["documentos"])

BUCKET = "documents"
INSERT_BATCH = 500
INTERRUPTED = "Se cortó la lectura porque se reinició el servidor. Borralo y volvé a subirlo."
STARTUP_SECONDS = 10  # La base corta a los 8: al dejar de esperar, ya no está cambiando nada.
COLUMNS = (
    "id, filename, mime_type, size_bytes, status, error_message, created_at, uploaded_by, folder_id"
)
# Cuántos se procesan a la vez; el resto espera. Es un cupo aparte del que usan los pedidos,
# para que subir muchos documentos juntos no deje a los demás sin respuesta.
_processing = CapacityLimiter(3)
# Ninguna empresa usa todo el cupo: si no, la que sube cien documentos hace esperar a las demás.
_processing_by_company = defaultdict(lambda: CapacityLimiter(2))


class Document(BaseModel):
    id: UUID
    filename: str
    mime_type: str
    size_bytes: int
    status: Literal["pending", "processing", "ready", "failed"]
    error_message: str | None
    created_at: datetime
    folder_id: UUID | None  # Sin carpeta, lo ve toda la empresa.
    can_delete: bool


class DocumentMove(BaseModel):
    folder_id: UUID | None


@router.post("", status_code=202, response_model=Document, dependencies=[SlowRequest])
def upload_document(
    file: UploadFile,
    membership: MembershipDep,
    supabase: SupabaseDep,
    ai: AIDep,
    background_tasks: BackgroundTasks,
    folder_id: Annotated[UUID | None, Form()] = None,
) -> dict:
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
    _require_folder(supabase, membership, folder_id)

    document_id = str(uuid4())
    storage_path = f"{membership.company_id}/{document_id}.{EXTENSIONS[mime_type]}"
    with quota(supabase, membership.company_id, "documents"):
        document = (
            supabase.table("documents")
            .insert(
                {
                    "id": document_id,
                    "company_id": membership.company_id,
                    "uploaded_by": membership.user_id,
                    "folder_id": folder_id and str(folder_id),
                    "filename": filename,
                    "mime_type": mime_type,
                    "size_bytes": len(content),
                    "storage_path": storage_path,
                }
            )
            .execute()
            .data[0]
        )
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
    return _for_user(document | {"status": "pending"}, membership)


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
        .or_(_visible(supabase, membership))
        .order("created_at", desc=True)
        .range(offset, offset + limit - 1)
        .execute()
        .data
    )
    return [_for_user(document, membership) for document in documents]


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
    supabase.rpc(
        "delete_document",
        {
            "p_company_id": membership.company_id,
            "p_document_id": str(document_id),
            "p_actor_id": membership.user_id,
        },
    ).execute()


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
    """Documento que esa persona puede mover o borrar."""
    rows = (
        supabase.table("documents")
        .select("storage_path, uploaded_by")
        .eq("id", str(document_id))
        .eq("company_id", membership.company_id)
        .neq("status", "uploading")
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


def fail_interrupted() -> None:
    """Al arrancar, da por fallido lo que quedó sin leer. Si no puede, el servidor prende igual."""
    try:
        failed = (
            connect(STARTUP_SECONDS)
            .rpc("fail_interrupted_documents", {"p_message": INTERRUPTED})
            .execute()
            .data
        )
    except Exception:  # La base todavía no responde, o le falta la migración.
        logger.exception("No se pudo revisar qué quedó a medio leer. Sigue así hasta otro arranque.")
        return
    if failed:
        logger.warning("Documentos que quedaron a medio leer y pasaron a fallidos: %s", failed)


async def _process_in_turn(supabase: Client, ai: GeminiAI, document: dict) -> None:
    async with _processing_by_company[document["company_id"]]:
        await to_thread.run_sync(process_document, supabase, ai, document, limiter=_processing)


def process_document(supabase: Client, ai: GeminiAI, document: dict) -> None:
    """Guarda los fragmentos con su embedding. Siempre intenta dejar un estado final."""
    document_id = document["id"]
    ai_answered = False

    def ask_ai[T](method: Callable[..., T], *arguments: object) -> T:
        """Anota si la IA contestó algo: entonces el documento cuenta, falle lo que falle después."""
        nonlocal ai_answered
        try:
            result = method(*arguments)
        except AIError as error:
            # Acá y no al final: se leen varias páginas a la vez, y sale el error de una sola.
            if error.counts:
                ai_answered = True
            raise
        ai_answered = True
        return result

    def set_status(status: str, error_message: str | None = None) -> bool:
        """Dice si lo cambió. No puede si lo borraron, ni si ya es fallido: otro servidor arrancó
        mientras tanto, lo dio por perdido y devolvió su cupo.
        """
        updated = (
            supabase.table("documents")
            .update({"status": status, "error_message": error_message})
            .eq("id", document_id)
            .neq("status", "failed")
            .execute()
            .data
        )
        return bool(updated)

    def exists() -> bool:
        return bool(supabase.table("documents").select("id").eq("id", document_id).execute().data)

    def fail(message: str) -> None:
        """Si la IA no contestó nada, además devuelve el cupo."""
        changed = set_status("failed", message)
        # Si no lo cambió y sigue estando, otro servidor ya devolvió su cupo. Si además lo borraron,
        # no se distingue y se devuelve uno de más: tienen que coincidir dos servidores.
        if not ai_answered and (changed or not exists()):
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
                content, document["mime_type"], partial(ask_ai, ai.transcribe), read_isolated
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
        if not set_status("ready"):
            delete_chunks()
    except ExtractionError as error:  # Cuenta igual: falló por el archivo.
        set_status("failed", str(error))
    except AIError as error:
        fail(str(error))
    except Exception:
        logger.exception("Falló el procesamiento del documento %s", document_id)
        # Primero el estado: si falla la limpieza, el documento igual queda como fallido.
        fail("Error interno al procesar el documento.")
        delete_chunks()
