"""Lo que un administrador configura para los Word y los PDF de su empresa."""

import logging
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Form, HTTPException, Response, UploadFile
from supabase import Client

from app.auth import AdminDep, SupabaseDep
from app.brand import Brand, BrandData
from app.documents import BUCKET, delete_leftover_files
from app.extraction import IMAGE_FORMATS, PNG, detect_type, prepare_logo
from app.files import MEDIA_TYPES, Block, GeneratedFile, WordContent
from app.limits import LOGO_TOO_LARGE, MAX_LOGO_BYTES, SlowRequest
from app.pages import ExtractionError
from app.pdf import render_file
from app.sandbox import isolated

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/companies/{company_id}/brand", tags=["imagen de la empresa"])

BAD_LOGO = "El logo tiene que ser una imagen PNG, JPG o WEBP"
_TEXT = "Este es un ejemplo de cómo salen los Word y los PDF que pedís en el chat."
_SAMPLE = GeneratedFile(
    content=WordContent(
        title="Documento de ejemplo",
        summary="",
        blocks=[
            Block(type="paragraph", text=_TEXT, table=[], sources=[1]),
            Block(type="heading", text="Un subtítulo", table=[], sources=[]),
            Block(type="bullet", text="Un punto de una lista", table=[], sources=[]),
            Block(type="bullet", text="Otro punto", table=[], sources=[]),
            Block(
                type="table",
                text="Una tabla",
                table=[["Producto", "Precio"], ["Tornillo", "$ 125"], ["Tuerca", "$ 90"]],
                sources=[1],
            ),
        ],
    ),
    labels={1: "Lista de precios.xlsx"},
)


class SavedBrand(BrandData):
    has_logo: bool


class BrandForm(BrandData):
    logo: UploadFile | None = None  # Sin uno nuevo, queda el que estaba.
    remove_logo: bool = False

    @property
    def data(self) -> BrandData:
        return BrandData(**self.model_dump(include=set(BrandData.model_fields)))


type BrandFormBody = Annotated[BrandForm, Form(media_type="multipart/form-data")]


@router.get("", response_model=SavedBrand)
def get_brand(admin: AdminDep, supabase: SupabaseDep) -> dict:
    row = _find(supabase, admin.company_id) or {}
    return row | {"has_logo": bool(row.get("logo_path"))}


@router.get("/logo", response_class=Response)
def get_logo(admin: AdminDep, supabase: SupabaseDep) -> Response:
    brand = load_brand(supabase, admin.company_id)
    if not brand or not brand.logo:
        raise HTTPException(404, "La empresa no tiene logo")
    return Response(brand.logo, media_type=PNG)


@router.put("", status_code=204, dependencies=[SlowRequest])
def save_brand(form: BrandFormBody, admin: AdminDep, supabase: SupabaseDep) -> None:
    logo, path = _read_logo(form.logo), None
    files = supabase.storage.from_(BUCKET)
    if logo:
        path = f"{admin.company_id}/logo-{uuid4()}.png"
        files.upload(path, logo, {"content-type": PNG})
    try:
        supabase.rpc(
            "save_brand",
            {
                "p_company_id": admin.company_id,
                "p_data": form.data.model_dump(),
                "p_keep_logo": not (logo or form.remove_logo),
                "p_logo_path": path,
            },
        ).execute()
    except Exception:
        if path:
            files.remove([path])
        raise
    delete_leftover_files(supabase)


@router.post("/sample", response_class=Response, dependencies=[SlowRequest])
def sample_file(
    form: BrandFormBody,
    admin: AdminDep,
    supabase: SupabaseDep,
    format: Literal["docx", "pdf"] = "docx",
) -> Response:
    """Un archivo con lo que hay en la pantalla, sin guardar nada."""
    logo = _read_logo(form.logo)
    if not logo and not form.remove_logo and (saved := load_brand(supabase, admin.company_id)):
        logo = saved.logo
    content = render_file(_SAMPLE, format, brand_or_none(form.data, logo))
    return Response(content, media_type=MEDIA_TYPES[format])


def load_brand(supabase: Client, company_id: str) -> Brand | None:
    """None si no configuró nada. Si el logo no se puede leer, viene sin logo."""
    row = _find(supabase, company_id)
    if not row:
        return None
    logo = None
    if row["logo_path"]:
        try:
            logo = supabase.storage.from_(BUCKET).download(row["logo_path"])
        except Exception:
            logger.exception("No se pudo leer el logo de la empresa %s", company_id)
    return brand_or_none(BrandData(**row), logo)


def brand_or_none(data: BrandData, logo: bytes | None) -> Brand | None:
    return Brand(data, logo) if logo or data != BrandData() else None


def _find(supabase: Client, company_id: str) -> dict | None:
    rows = supabase.table("company_brand").select("*").eq("company_id", company_id).execute().data
    return rows[0] if rows else None


def _read_logo(upload: UploadFile | None) -> bytes | None:
    """Dibujado de nuevo: del archivo que subieron no queda nada más que la imagen."""
    if not upload:
        return None
    content = upload.file.read(MAX_LOGO_BYTES + 1)
    if len(content) > MAX_LOGO_BYTES:
        raise HTTPException(413, LOGO_TOO_LARGE)
    mime_type = detect_type(upload.filename or "", content)
    if mime_type not in IMAGE_FORMATS:
        raise HTTPException(415, BAD_LOGO)
    try:
        return isolated(prepare_logo, content, mime_type)
    except ExtractionError as error:
        raise HTTPException(422, str(error)) from error
