from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

from PIL import Image
from supabase import AuthApiError

from app.ai import Answer


def make_pdf(*page_texts: str) -> bytes:
    """PDF mínimo con una línea de texto por página."""
    page_ids = [4 + 2 * i for i in range(len(page_texts))]
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_texts)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for page_id, text in zip(page_ids, page_texts):
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET" if text else ""
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page_id + 1} 0 R >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")

    pdf = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    pdf += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    pdf += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return pdf


def make_image(
    image_format: str = "PNG", size: tuple[int, int] = (40, 20), **options
) -> bytes:
    """Imagen lisa. Con formato PDF, equivale a una página escaneada."""
    output = BytesIO()
    Image.new("RGB", size, "white").save(output, image_format, **options)
    return output.getvalue()


class FakeQuery:
    def __init__(self, db: "FakeSupabase", table: str) -> None:
        self.db, self.name = db, table
        self.action, self.payload = "select", None
        self.filters: list[tuple[str, object]] = []
        self.window: tuple[int, int] | None = None

    def select(self, _columns: str) -> "FakeQuery":
        return self

    def insert(self, payload) -> "FakeQuery":
        self.action, self.payload = "insert", payload
        return self

    def update(self, payload) -> "FakeQuery":
        self.action, self.payload = "update", payload
        return self

    def delete(self) -> "FakeQuery":
        self.action = "delete"
        return self

    def eq(self, column: str, value: object) -> "FakeQuery":
        self.filters.append((column, value))
        return self

    def limit(self, count: int) -> "FakeQuery":
        return self.range(0, count - 1)

    def order(self, _column: str, *, desc: bool = False) -> "FakeQuery":
        return self

    def range(self, start: int, end: int) -> "FakeQuery":
        self.window = (start, end + 1)
        return self

    def execute(self) -> SimpleNamespace:
        if (self.name, self.action) in self.db.failures:
            raise RuntimeError("falla simulada")
        rows = self.db.tables[self.name]
        if self.action == "insert":
            payload = self.payload if isinstance(self.payload, list) else [self.payload]
            new = [dict(row) for row in payload]
            if self.name == "documents":
                defaults = {
                    "status": "pending",
                    "error_message": None,
                    "created_at": datetime.now(UTC).isoformat(),
                }
                new = [defaults | row for row in new]
            rows.extend(new)
            return SimpleNamespace(data=[dict(row) for row in new])

        found = [r for r in rows if all(r[c] == v for c, v in self.filters)]
        if self.action == "update":
            for row in found:
                row.update(self.payload)
        elif self.action == "delete":
            self.db.tables[self.name] = [r for r in rows if r not in found]
        elif self.window:
            found = found[slice(*self.window)]
        return SimpleNamespace(data=[dict(row) for row in found])


def make_member(company_id: str, user_id: str, name: str) -> dict:
    """Fila de company_members con la empresa incluida, como la devuelve el join."""
    return {
        "company_id": company_id,
        "user_id": user_id,
        "companies": {"id": company_id, "name": name},
    }


class FakeSupabase:
    """Doble en memoria con lo mínimo que usa la API."""

    def __init__(self, users: dict[str, str], members: list[tuple[str, str]]) -> None:
        self.users = users
        self.tables: dict[str, list[dict]] = {
            "company_members": [make_member(c, u, "Empresa") for c, u in members],
            "documents": [],
            "document_chunks": [],
        }
        self.files: dict[str, bytes] = {}
        self.failures: set[tuple[str, str]] = set()
        self.auth = SimpleNamespace(get_user=self._get_user)
        self.storage = SimpleNamespace(
            from_=lambda _bucket: SimpleNamespace(upload=self._upload)
        )

    def table(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)

    def rpc(self, name: str, params: dict) -> SimpleNamespace:
        if name == "create_company":
            row = make_member(str(uuid4()), params["p_user_id"], params["p_name"])
            self.tables["company_members"].append(row)
            data = [row["companies"]]
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))
        assert name == "match_document_chunks"
        ready = {d["id"]: d for d in self.tables["documents"] if d["status"] == "ready"}
        found = [
            {
                "document_id": c["document_id"],
                "filename": ready[c["document_id"]]["filename"],
                "page_number": c["page_number"],
                "content": c["content"],
                "similarity": 1.0,
            }
            for c in self.tables["document_chunks"]
            if c["company_id"] == params["p_company_id"] and c["document_id"] in ready
        ][: params["p_match_count"]]
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=found))

    def _get_user(self, token: str) -> SimpleNamespace:
        if token not in self.users:
            raise AuthApiError("invalid JWT", 403, "bad_jwt")
        return SimpleNamespace(user=SimpleNamespace(id=self.users[token]))

    def _upload(self, path: str, content: bytes, _options: dict) -> None:
        if ("storage", "upload") in self.failures:
            raise RuntimeError("falla simulada")
        self.files[path] = content


class FakeAI:
    def __init__(self) -> None:
        self.error: Exception | None = None
        self.sources = [1]
        self.transcript = "Texto escaneado"
        self.seen: list[dict] = []

    def embed_documents(self, _title: str, texts: list[str]) -> list[list[float]]:
        self._maybe_fail()
        return [[1.0, 0.0] for _ in texts]

    def transcribe(self, _content: bytes, _mime_type: str) -> str:
        self._maybe_fail()
        return self.transcript

    def embed_query(self, _question: str) -> list[float]:
        self._maybe_fail()
        return [1.0, 0.0]

    def answer(self, _question: str, fragments: list[dict]) -> Answer:
        self.seen = fragments
        return Answer(answer="Respuesta", sources=self.sources)

    def _maybe_fail(self) -> None:
        if self.error:
            raise self.error
