"""Arma un archivo leyendo los documentos completos, no solo los fragmentos más parecidos."""

from dataclasses import dataclass

from supabase import Client

from app.ai import GeminiAI
from app.auth import Membership
from app.chunking import without_overlap
from app.documents import current_documents
from app.files import FileFormat, GeneratedFile, cited_numbers
from app.pages import page_label

# Cerca de 60 mil tokens: entra holgado en el límite por minuto del plan gratis de Gemini.
MAX_CHARS = 200_000
MAX_DOCUMENTS = 100
MAX_PARTIAL_FRAGMENTS = 50
MAX_SHOWN_SOURCES = 12
MAX_ATTEMPTS = 3
PAGE_SIZE = 1000  # Máximo de filas que devuelve Supabase por consulta.


@dataclass(frozen=True)
class FileAnswer:
    answer: str
    sources: list[dict]
    file: GeneratedFile | None
    document_ids: set[str]  # Todos los que usó o nombra, no solo los de las fuentes que se muestran.


def create_file(
    supabase: Client,
    ai: GeminiAI,
    membership: Membership,
    request: str,
    embedding: list[float],
    file_format: FileFormat,
    document_ids: list[str] | None,
) -> FileAnswer:
    fragments, partial = _read_documents(supabase, membership, embedding, document_ids)
    content = ai.build_file(request, fragments, file_format)
    cited = [n for n in cited_numbers(content) if 1 <= n <= len(fragments)]
    if not cited:
        # Sin ninguna fuente, el archivo estaría vacío o inventado.
        answer = content.summary or "No encontré datos para armar ese archivo."
        return FileAnswer(answer, [], None, set())

    file = GeneratedFile(
        content=content,
        labels={n: _label(fragments[n - 1]) for n in cited},
        as_pdf=file_format == "pdf",
    )
    answer = content.summary or f"Armé el archivo «{content.title}»."
    if partial:
        shown = list(partial.values())[:5]
        names = ", ".join(shown) + (f" y {len(partial) - 5} más" if len(partial) > 5 else "")
        answer += (
            f"\n\nAtención: no pude leer completos todos los documentos, así que pueden faltar"
            f" datos. De estos usé solo las partes más relacionadas con tu pedido: {names}."
        )
    # En el chat alcanza con una fuente por página; el archivo tiene el detalle.
    by_page: dict[tuple, dict] = {}
    for number in cited:
        fragment = fragments[number - 1]
        by_page.setdefault((fragment["document_id"], fragment["page_number"]), fragment)
    used = {fragments[number - 1]["document_id"] for number in cited} | set(partial)
    return FileAnswer(answer, list(by_page.values())[:MAX_SHOWN_SOURCES], file, used)


def _label(fragment: dict) -> str:
    page = page_label(fragment["filename"], fragment["page_number"])
    return fragment["filename"] + (f", {page}" if page else "")


def _read_documents(
    supabase: Client,
    membership: Membership,
    embedding: list[float],
    document_ids: list[str] | None,
) -> tuple[list[dict], dict[str, str]]:
    """Fragmentos en orden de lectura, y los nombres de los documentos que no entraron enteros."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        chosen = current_documents(supabase, membership, document_ids)
        fragments, partial, whole = _try_to_read(supabase, membership, embedding, chosen)
        # Si reemplazan uno justo mientras se lee, queda por la mitad o vacío: se lee la nueva.
        if whole or attempt == MAX_ATTEMPTS:
            return fragments, partial
    raise AssertionError


def _try_to_read(
    supabase: Client,
    membership: Membership,
    embedding: list[float],
    document_ids: list[str] | None,
) -> tuple[list[dict], dict[str, str], bool]:
    """Además dice si los que entraban se leyeron enteros."""
    search = {
        "p_company_id": membership.company_id,
        "p_user_id": membership.user_id,
        "p_query_embedding": embedding,
        "p_document_ids": document_ids,
    }
    ranked = supabase.rpc("rank_visible_documents", search).execute().data
    complete: dict[str, str] = {}
    partial: dict[str, str] = {}
    available = MAX_CHARS
    for document in ranked:
        fits = document["char_count"] <= available and len(complete) < MAX_DOCUMENTS
        if fits:
            available -= document["char_count"]
        (complete if fits else partial)[document["document_id"]] = document["filename"]

    chunks = _read_chunks(supabase, membership.company_id, list(complete)) if complete else []
    expected = sum(d["char_count"] for d in ranked if d["document_id"] in complete)
    whole = sum(len(chunk["content"]) for chunk in chunks) == expected
    fragments = in_reading_order(chunks, complete)
    if partial:
        best = (
            supabase.rpc("search_chunks", search | {"p_match_count": MAX_PARTIAL_FRAGMENTS})
            .execute()
            .data
        )
        fragments += [f for f in best if f["document_id"] in partial]
    return fragments, partial, whole


def _read_chunks(supabase: Client, company_id: str, document_ids: list[str]) -> list[dict]:
    rows: list[dict] = []
    while len(rows) % PAGE_SIZE == 0:
        page = (
            supabase.table("document_chunks")
            .select("id, document_id, page_number, content")
            .eq("company_id", company_id)
            .in_("document_id", document_ids)
            .order("document_id")
            .order("chunk_index")
            .range(len(rows), len(rows) + PAGE_SIZE - 1)
            .execute()
            .data
        )
        if not page:
            break
        rows += page
    return rows


def in_reading_order(rows: list[dict], names: dict[str, str]) -> list[dict]:
    """Los fragmentos de esos documentos, sin lo que se repite de uno a otro."""
    # Los más relacionados con el pedido van primero; dentro de cada uno, en orden.
    position = {document_id: index for index, document_id in enumerate(names)}
    rows.sort(key=lambda row: position[row["document_id"]])
    fragments: list[dict] = []
    previous: dict | None = None
    for row in rows:
        text = row["content"]
        if previous and all(previous[k] == row[k] for k in ("document_id", "page_number")):
            # Lo repetido entre fragmentos haría aparecer dos veces la misma fila.
            text = without_overlap(previous["content"], text)
        previous = row
        if text:
            fragments.append(
                {
                    "chunk_id": row["id"],
                    "document_id": row["document_id"],
                    "filename": names[row["document_id"]],
                    "page_number": row["page_number"],
                    "content": text,
                }
            )
    return fragments
