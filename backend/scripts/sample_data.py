"""Datos inventados del entorno de pruebas. Es el único lugar con las contraseñas de prueba."""

from hashlib import sha256
from io import BytesIO

import psycopg
from reportlab.pdfgen.canvas import Canvas
from supabase import Client

from app.documents import BUCKET, process_document
from app.extraction import EXTENSIONS, detect_type
from app.simulated_ai import SimulatedAI

PASSWORD = "Prueba1234"  # La misma para todos.

COMPANY_A = "a0000000-0000-4000-8000-000000000000"
COMPANY_B = "b0000000-0000-4000-8000-000000000000"
COMPANIES = {COMPANY_A: "Empresa A", COMPANY_B: "Empresa B"}

ANA = "a0000000-0000-4000-8000-000000000001"
BETO = "a0000000-0000-4000-8000-000000000002"
CARO = "a0000000-0000-4000-8000-000000000003"
DANI = "a0000000-0000-4000-8000-000000000004"
EVA = "b0000000-0000-4000-8000-000000000001"
PEOPLE = [
    (ANA, "ana@empresa-a.example.com", COMPANY_A, "admin"),
    (BETO, "beto@empresa-a.example.com", COMPANY_A, "admin"),
    (CARO, "caro@empresa-a.example.com", COMPANY_A, "member"),  # Ve la carpeta privada.
    (DANI, "dani@empresa-a.example.com", COMPANY_A, "member"),  # No la ve.
    (EVA, "eva@empresa-b.example.com", COMPANY_B, "admin"),
]

PRIVATE_FOLDER = "a0000000-0000-4000-8000-0000000000f1"


def make_pdf(*pages: str) -> bytes:
    output = BytesIO()
    canvas = Canvas(output, invariant=1)  # Sin la fecha de hoy: sale siempre igual.
    for page in pages:
        text = canvas.beginText(72, 760)
        text.textLines(page)
        canvas.drawText(text)
        canvas.showPage()
    canvas.save()
    return output.getvalue()


# Empresa, quién lo subió, carpeta, nombre y contenido.
DOCUMENTS = [
    (
        COMPANY_A,
        ANA,
        None,
        "Contrato de alquiler.pdf",
        make_pdf(
            "CONTRATO DE ALQUILER\nInmueble: depósito de la calle Inventada 123.\n"
            "Inquilino: Empresa A. Monto: $ 850.000 por mes.",
            "El contrato empieza el 01/03/2026 y vence el 28/02/2028.\n"
            "Para renovarlo hay que avisar 60 días antes.",
        ),
    ),
    (
        COMPANY_A,
        ANA,
        None,
        "Lista de precios.csv",
        "Producto;Precio\nTornillo;100\nTuerca;80\nArandela;35\n".encode(),
    ),
    (
        COMPANY_A,
        DANI,
        None,
        "Horarios.txt",
        "La oficina abre de lunes a viernes, de 9 a 18.\nLos sábados, de 9 a 13.\n".encode(),
    ),
    (
        COMPANY_A,
        BETO,
        PRIVATE_FOLDER,
        "Sueldos.csv",
        "Persona;Sueldo\nCaro Inventada;1200000\nDani Inventado;1150000\n".encode(),
    ),
    (
        COMPANY_B,
        EVA,
        None,
        "Catálogo.csv",
        "Producto;Precio\nCafé en grano;18000\nYerba;4200\n".encode(),
    ),
    (
        COMPANY_B,
        EVA,
        None,
        "Reglamento interno.txt",
        "Las vacaciones se piden con 45 días de anticipación.\n".encode(),
    ),
]


def load(db: Client, database_url: str) -> None:
    """Carga todo en una base recién creada.

    Lo que la app hace solo con funciones que lo anotan en el registro, acá va directo a la base: así
    los identificadores y las fechas son siempre iguales.
    """
    with psycopg.connect(database_url, autocommit=True) as sql:
        _load(db, sql)


def _load(db: Client, sql: psycopg.Connection) -> None:
    for company in COMPANIES.items():
        sql.execute("insert into public.companies (id, name) values (%s, %s)", company)
    for user_id, email, company_id, role in PEOPLE:
        db.auth.admin.create_user(
            {"id": user_id, "email": email, "password": PASSWORD, "email_confirm": True}
        )
        sql.execute(
            "insert into public.company_members (company_id, user_id, role) values (%s, %s, %s)",
            (company_id, user_id, role),
        )

    folder = {"id": PRIVATE_FOLDER, "company_id": COMPANY_A, "name": "Dirección"}
    db.table("folders").insert(folder | {"restricted": True}).execute()
    db.table("folder_members").insert(
        {"folder_id": PRIVATE_FOLDER, "company_id": COMPANY_A, "user_id": CARO}
    ).execute()

    for number, document in enumerate(DOCUMENTS, start=1):
        _load_document(db, sql, number, *document)


def _load_document(
    db: Client, sql: psycopg.Connection, number: int, company_id: str, user_id: str,
    folder_id: str | None, filename: str, content: bytes,
) -> None:
    document_id = f"{company_id[0]}0000000-0000-4000-8000-0000000000d{number}"
    mime_type = detect_type(filename, content)
    document = {
        "id": document_id,
        "company_id": company_id,
        "uploaded_by": user_id,
        "folder_id": folder_id,
        "filename": filename,
        "mime_type": mime_type,
        "size_bytes": len(content),
        "storage_path": f"{company_id}/{document_id}.{EXTENSIONS[mime_type]}",
        "created_at": f"2026-12-01T12:0{number}:00Z",
        "status": "pending",
        "content_hash": sha256(content).hexdigest(),
        "replaces": None,
    }
    columns, values = ", ".join(document), ", ".join(["%s"] * len(document))
    sql.execute(
        f"insert into public.documents ({columns}) values ({values})", tuple(document.values())
    )
    db.storage.from_(BUCKET).upload(
        document["storage_path"], content, {"content-type": mime_type}
    )
    # La lectura es la misma de la app: acá solo cambia la IA.
    process_document(db, SimulatedAI(), document)
    saved = db.table("documents").select("status").eq("id", document_id).execute().data
    if saved != [{"status": "ready"}]:
        raise RuntimeError(f"No se pudo leer el documento de prueba {filename}")
